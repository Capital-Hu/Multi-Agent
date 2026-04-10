from __future__ import annotations

import json
import os
from collections import defaultdict, deque
from datetime import datetime
from time import perf_counter
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlmodel import Session, select

from app.models import (
    Agent,
    ApprovalRequest,
    ApprovalStatus,
    Message,
    MessageType,
    Task,
    TaskStatus,
    WorkflowDefinition,
    WorkflowNodeType,
)
from app.services.telemetry import CallTelemetry, extract_token_usage, measure_latency_ms, persist_message_and_call_log
from app.services.tool_runtime import execute_tool

_CHECKPOINTER = InMemorySaver()


def _safe_json_loads(raw_json: str) -> dict[str, Any]:
    data = json.loads(raw_json) if raw_json else {}
    if not isinstance(data, dict):
        raise ValueError("WorkflowDefinition.graph_json must be a JSON object")
    return data


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, default=str)


def _build_adjacency(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    parents: dict[str, list[str]] = defaultdict(list)
    children: dict[str, list[str]] = defaultdict(list)
    node_ids = {str(node["id"]) for node in nodes}
    for edge in edges:
        source = str(edge["source"])
        target = str(edge["target"])
        if source not in node_ids or target not in node_ids:
            continue
        children[source].append(target)
        parents[target].append(source)
    return parents, children


def _topological_order(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> list[str]:
    node_ids = [str(node["id"]) for node in nodes]
    parents, children = _build_adjacency(nodes, edges)
    indegree = {node_id: len(parents[node_id]) for node_id in node_ids}
    queue = deque([node_id for node_id in node_ids if indegree[node_id] == 0])
    ordered: list[str] = []

    while queue:
        node_id = queue.popleft()
        ordered.append(node_id)
        for child in children.get(node_id, []):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)

    if len(ordered) != len(node_ids):
        raise ValueError("Workflow graph contains a cycle or invalid dependency references")
    return ordered


class WorkflowGraphRunner:
    def __init__(self, session: Session):
        self.session = session
        self.llm: ChatOpenAI | None = None

    def _get_llm(self) -> ChatOpenAI:
        if self.llm is None:
            self.llm = ChatOpenAI(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                temperature=0.3,
                api_key=os.getenv("OPENAI_API_KEY"),
                base_url=os.getenv("OPENAI_API_BASE_URL"),
            )
        return self.llm

    def run_workflow(self, task_id: int, workflow_definition_id: int) -> None:
        self._execute(task_id=task_id, workflow_definition_id=workflow_definition_id)

    def resume_approval(self, approval_request_id: int, approved: bool, comment: str = "") -> None:
        approval_request = self.session.get(ApprovalRequest, approval_request_id)
        if not approval_request:
            raise ValueError("Approval request not found")

        task = self.session.get(Task, approval_request.task_id)
        if not task:
            raise ValueError("Task not found")

        task.status = TaskStatus.RUNNING
        self.session.add(task)
        self.session.commit()

        self._update_approval_request(
            approval_request,
            status=ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED,
            decision_comment=comment,
            resolved_at=datetime.utcnow(),
        )

        self._execute(
            task_id=approval_request.task_id,
            workflow_definition_id=approval_request.workflow_definition_id,
            thread_id=approval_request.thread_id,
            resume_command=Command(
                resume={
                    "approved": approved,
                    "comment": comment,
                    "approval_request_id": approval_request_id,
                }
            ),
        )

    def _execute(
        self,
        *,
        task_id: int,
        workflow_definition_id: int,
        thread_id: str | None = None,
        resume_command: Command | None = None,
    ) -> None:
        task = self.session.get(Task, task_id)
        workflow_definition = self.session.get(WorkflowDefinition, workflow_definition_id)
        if not task or not workflow_definition:
            return

        if task.status == TaskStatus.PENDING:
            task.status = TaskStatus.RUNNING
            task.workflow_definition_id = workflow_definition_id
            self.session.add(task)
            self.session.commit()

        thread_id = thread_id or f"task-{task_id}"
        config = {"configurable": {"thread_id": thread_id}}
        state: dict[str, Any] = {
            "completed_nodes": [],
            "executed_nodes": [],
            "next_node": "",
            "scheduler_iterations": 0,
            "terminated": False,
            "final_status": None,
            "task_id": task_id,
            "workflow_definition_id": workflow_definition_id,
        }

        existing_user_message = self.session.exec(
            select(Message).where(Message.task_id == task_id, Message.type == MessageType.USER)
        ).first()
        if not existing_user_message:
            persist_message_and_call_log(
                self.session,
                task_id=task_id,
                workflow_definition_id=workflow_definition_id,
                node_id="user-input",
                node_type=WorkflowNodeType.END,
                call_kind=MessageType.USER,
                content=task.user_query,
                telemetry=CallTelemetry(call_metadata={"source": "workflow-start"}),
            )

        stream_input: Any = resume_command if resume_command is not None else state
        interrupted = False

        try:
            graph = self._build_graph(task_id=task_id, workflow_definition=workflow_definition)
            for chunk in graph.stream(stream_input, config):
                if "__interrupt__" in chunk:
                    interrupted = True
                    interrupt_obj = chunk["__interrupt__"][0]
                    interrupt_value = getattr(interrupt_obj, "value", {}) or {}
                    interrupt_id = getattr(interrupt_obj, "id", "")
                    self._register_approval_interrupt(
                        task_id=task_id,
                        workflow_definition_id=workflow_definition_id,
                        thread_id=thread_id,
                        interrupt_id=interrupt_id,
                        interrupt_value=interrupt_value,
                    )
                    task.status = TaskStatus.AWAITING_APPROVAL
                    self.session.add(task)
                    self.session.commit()
                    return

                if isinstance(chunk, dict):
                    for value in chunk.values():
                        if isinstance(value, dict):
                            state.update(value)

            if interrupted:
                return

            final_status = state.get("final_status")
            if final_status == "REJECTED":
                task.status = TaskStatus.REJECTED
            elif final_status == "FAILED_LOOP":
                persist_message_and_call_log(
                    self.session,
                    task_id=task_id,
                    workflow_definition_id=workflow_definition_id,
                    node_id="workflow-guard",
                    node_type=WorkflowNodeType.END,
                    call_kind=MessageType.TOOL,
                    content="Workflow terminated by loop guard due to excessive scheduler iterations.",
                    telemetry=CallTelemetry(call_metadata={"final_status": final_status}),
                )
                task.status = TaskStatus.FAILED
            else:
                task.status = TaskStatus.COMPLETED
            self.session.add(task)
            self.session.commit()
        except Exception as exc:
            persist_message_and_call_log(
                self.session,
                task_id=task_id,
                workflow_definition_id=workflow_definition_id,
                node_id="workflow-error",
                node_type=WorkflowNodeType.END,
                call_kind=MessageType.TOOL,
                content=f"Workflow failed: {exc}",
                telemetry=CallTelemetry(call_metadata={"error": str(exc)}),
            )
            task.status = TaskStatus.FAILED
            self.session.add(task)
            self.session.commit()

    def _build_graph(self, task_id: int, workflow_definition: WorkflowDefinition):
        payload = _safe_json_loads(workflow_definition.graph_json)
        nodes = list(payload.get("nodes", []))
        edges = list(payload.get("edges", []))
        ordered_node_ids = _topological_order(nodes, edges)
        node_map = {str(node["id"]): node for node in nodes}
        parents, _ = _build_adjacency(nodes, edges)
        max_scheduler_iterations = max(4, len(ordered_node_ids) * 2 + 2)
        node_types = {
            node_id: WorkflowNodeType(str(node_map[node_id].get("type", "agent")))
            for node_id in ordered_node_ids
        }

        graph = StateGraph(dict)

        def scheduler(state: dict[str, Any]) -> dict[str, Any]:
            iteration = int(state.get("scheduler_iterations", 0)) + 1
            if state.get("terminated"):
                return {
                    "next_node": "__end__",
                    "scheduler_iterations": iteration,
                    "executed_nodes": list(state.get("executed_nodes", [])),
                    "completed_nodes": list(state.get("completed_nodes", [])),
                }

            completed_list = list(dict.fromkeys(state.get("completed_nodes", [])))
            executed_list = list(dict.fromkeys(state.get("executed_nodes", [])))
            completed = set(completed_list)
            executed = set(executed_list)
            ready_nodes: list[str] = []
            for node_id in ordered_node_ids:
                if node_id in executed:
                    continue
                if all(parent in completed for parent in parents.get(node_id, [])):
                    ready_nodes.append(node_id)

            if iteration > max_scheduler_iterations:
                return {
                    "next_node": "__end__",
                    "terminated": True,
                    "final_status": "FAILED_LOOP",
                    "scheduler_iterations": iteration,
                    "executed_nodes": executed_list,
                    "completed_nodes": completed_list,
                }

            if ready_nodes:
                ready_non_end = [node_id for node_id in ready_nodes if node_types.get(node_id) != WorkflowNodeType.END]
                if ready_non_end:
                    next_node = ready_non_end[0]
                else:
                    # END nodes should only run after every non-END node has been executed.
                    remaining_non_end = [
                        node_id
                        for node_id in ordered_node_ids
                        if node_types.get(node_id) != WorkflowNodeType.END and node_id not in executed
                    ]
                    if remaining_non_end:
                        return {
                            "next_node": "__end__",
                            "terminated": True,
                            "final_status": "FAILED_LOOP",
                            "scheduler_iterations": iteration,
                            "executed_nodes": executed_list,
                            "completed_nodes": completed_list,
                        }
                    next_node = ready_nodes[0]
            else:
                next_node = "__end__"
            return {
                "next_node": next_node,
                "scheduler_iterations": iteration,
                "executed_nodes": executed_list,
                "completed_nodes": completed_list,
            }

        def route_next(state: dict[str, Any]) -> str:
            return state.get("next_node", "__end__")

        graph.add_node("scheduler", scheduler)

        for node_id in ordered_node_ids:
            graph.add_node(
                f"node_{node_id}",
                self._build_node_executor(task_id=task_id, workflow_definition=workflow_definition, node=node_map[node_id], parents=parents.get(node_id, [])),
            )
            graph.add_edge(f"node_{node_id}", "scheduler")

        graph.add_edge(START, "scheduler")
        graph.add_conditional_edges(
            "scheduler",
            route_next,
            {**{node_id: f"node_{node_id}" for node_id in ordered_node_ids}, "__end__": END},
        )

        return graph.compile(checkpointer=_CHECKPOINTER)

    def _build_node_executor(
        self,
        *,
        task_id: int,
        workflow_definition: WorkflowDefinition,
        node: dict[str, Any],
        parents: list[str],
    ):
        node_id = str(node["id"])
        node_type = WorkflowNodeType(str(node.get("type", "agent")))

        def execute(state: dict[str, Any]) -> dict[str, Any]:
            executed_nodes = list(state.get("executed_nodes", []))
            completed_nodes = list(state.get("completed_nodes", []))
            if node_id in executed_nodes:
                return {}

            executed_nodes.append(node_id)

            if node_type == WorkflowNodeType.AGENT:
                return self._execute_agent_node(
                    task_id=task_id,
                    workflow_definition=workflow_definition,
                    node=node,
                    node_id=node_id,
                    node_type=node_type,
                    parents=parents,
                    executed_nodes=executed_nodes,
                    completed_nodes=completed_nodes,
                    state=state,
                )

            if node_type == WorkflowNodeType.TOOL:
                return self._execute_tool_node(
                    task_id=task_id,
                    workflow_definition=workflow_definition,
                    node=node,
                    node_id=node_id,
                    node_type=node_type,
                    parents=parents,
                    executed_nodes=executed_nodes,
                    completed_nodes=completed_nodes,
                    state=state,
                )

            if node_type == WorkflowNodeType.APPROVAL:
                return self._execute_approval_node(
                    task_id=task_id,
                    workflow_definition=workflow_definition,
                    node=node,
                    node_id=node_id,
                    node_type=node_type,
                    parents=parents,
                    executed_nodes=executed_nodes,
                    completed_nodes=completed_nodes,
                    state=state,
                )

            started_at = perf_counter()
            persist_message_and_call_log(
                self.session,
                task_id=task_id,
                workflow_definition_id=workflow_definition.id or 0,
                node_id=node_id,
                node_type=node_type,
                call_kind=MessageType.TOOL,
                content=f"Workflow end reached at node {node_id}",
                telemetry=CallTelemetry(
                    latency_ms=measure_latency_ms(started_at),
                    call_metadata={"terminal_node": node, "parents": parents},
                ),
            )
            completed_nodes.append(node_id)
            return {"executed_nodes": executed_nodes, "completed_nodes": completed_nodes}

        return execute

    def _execute_agent_node(
        self,
        *,
        task_id: int,
        workflow_definition: WorkflowDefinition,
        node: dict[str, Any],
        node_id: str,
        node_type: WorkflowNodeType,
        parents: list[str],
        executed_nodes: list[str],
        completed_nodes: list[str],
        state: dict[str, Any],
    ) -> dict[str, Any]:
        llm = self._get_llm()
        agent_id = node.get("data", {}).get("agentId")
        if agent_id is None:
            raise ValueError(f"Agent node {node_id} is missing agentId")
        agent = self.session.get(Agent, int(agent_id))
        if not agent:
            raise ValueError(f"Agent {agent_id} not found")

        history = self.session.exec(select(Message).where(Message.task_id == task_id).order_by(Message.id)).all()
        history_text = "\n".join(
            f"[{message.type}] agent={message.sender_agent_id or 'user'}: {message.content}" for message in history
        )
        latest_message = history[-1] if history else None
        tool_outputs = self._execute_agent_tools(
            task_id=task_id,
            workflow_definition=workflow_definition,
            node_id=node_id,
            agent=agent,
            input_text=(latest_message.content if latest_message else self.session.get(Task, task_id).user_query),
            parent_nodes=parents,
        )
        started_at = perf_counter()
        response = llm.invoke(
            [
                SystemMessage(
                    content=(
                        "You are an agent inside a LangGraph DAG workflow. "
                        "Respond based on the provided context and keep the answer concise.\n\n"
                        f"Persona prompt:\n{agent.persona_prompt}\n\n"
                        f"Tools enabled on this agent:\n{agent.tool_names or 'None'}"
                    )
                ),
                HumanMessage(
                    content=(
                        f"Task query:\n{self.session.get(Task, task_id).user_query}\n\n"
                        f"History:\n{history_text}\n\n"
                        f"Tool outputs:\n{tool_outputs or 'No tool output'}\n\n"
                        f"Current node: {node.get('data', {}).get('label', node_id)}"
                    )
                ),
            ]
        )
        input_tokens, output_tokens = extract_token_usage(response)
        telemetry = CallTelemetry(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=measure_latency_ms(started_at),
            call_metadata={
                "model": getattr(llm, "model_name", None),
                "node": node,
                "parents": parents,
                "usage_metadata": getattr(response, "usage_metadata", None),
                "response_metadata": getattr(response, "response_metadata", None),
            },
        )
        persist_message_and_call_log(
            self.session,
            task_id=task_id,
            workflow_definition_id=workflow_definition.id or 0,
            node_id=node_id,
            node_type=node_type,
            call_kind=MessageType.LLM,
            content=response.content,
            sender_agent_id=agent.id,
            telemetry=telemetry,
        )
        completed_nodes.append(node_id)
        return {"executed_nodes": executed_nodes, "completed_nodes": completed_nodes}

    def _execute_tool_node(
        self,
        *,
        task_id: int,
        workflow_definition: WorkflowDefinition,
        node: dict[str, Any],
        node_id: str,
        node_type: WorkflowNodeType,
        parents: list[str],
        executed_nodes: list[str],
        completed_nodes: list[str],
        state: dict[str, Any],
    ) -> dict[str, Any]:
        tool_name = node.get("data", {}).get("toolName") or node.get("data", {}).get("label", "tool")
        started_at = perf_counter()
        latest_message = self.session.exec(select(Message).where(Message.task_id == task_id).order_by(Message.id.desc())).first()
        input_text = latest_message.content if latest_message else self.session.get(Task, task_id).user_query
        tool_output = execute_tool(
            self.session,
            tool_name=tool_name,
            input_text=input_text,
            tool_config=node.get("data", {}),
            context={
                "task_id": task_id,
                "workflow_definition_id": workflow_definition.id,
                "node_id": node_id,
                "node_type": node_type.value,
                "parents": parents,
            },
        )
        telemetry = CallTelemetry(
            input_tokens=0,
            output_tokens=0,
            latency_ms=measure_latency_ms(started_at),
            call_metadata={
                "tool_name": tool_name,
                "input": input_text,
                "tool_config": node.get("data", {}),
                "parents": parents,
            },
        )
        persist_message_and_call_log(
            self.session,
            task_id=task_id,
            workflow_definition_id=workflow_definition.id or 0,
            node_id=node_id,
            node_type=node_type,
            call_kind=MessageType.TOOL,
            content=tool_output,
            telemetry=telemetry,
        )
        completed_nodes.append(node_id)
        return {"executed_nodes": executed_nodes, "completed_nodes": completed_nodes}

    def _execute_approval_node(
        self,
        *,
        task_id: int,
        workflow_definition: WorkflowDefinition,
        node: dict[str, Any],
        node_id: str,
        node_type: WorkflowNodeType,
        parents: list[str],
        executed_nodes: list[str],
        completed_nodes: list[str],
        state: dict[str, Any],
    ) -> dict[str, Any]:
        task = self.session.get(Task, task_id)
        approval_prompt = node.get("data", {}).get("approvalPrompt") or node.get("data", {}).get("label", "Approval required")
        interrupt_value = {
            "task_id": task_id,
            "workflow_definition_id": workflow_definition.id,
            "node_id": node_id,
            "node_type": node_type.value,
            "approval_prompt": approval_prompt,
            "state": {
                **state,
                "executed_nodes": executed_nodes,
                "completed_nodes": completed_nodes,
                "parents": parents,
            },
        }
        decision = interrupt(interrupt_value)
        approved = bool(decision.get("approved")) if isinstance(decision, dict) else bool(decision)
        comment = str(decision.get("comment", "")) if isinstance(decision, dict) else ""
        started_at = perf_counter()

        if approved:
            persist_message_and_call_log(
                self.session,
                task_id=task_id,
                workflow_definition_id=workflow_definition.id or 0,
                node_id=node_id,
                node_type=node_type,
                call_kind=MessageType.TOOL,
                content=f"Human approval granted for node {node_id}",
                telemetry=CallTelemetry(
                    latency_ms=measure_latency_ms(started_at),
                    call_metadata={
                        "approved": True,
                        "comment": comment,
                        "approval_prompt": approval_prompt,
                        "parents": parents,
                    },
                ),
            )
            completed_nodes.append(node_id)
            return {
                "executed_nodes": executed_nodes,
                "completed_nodes": completed_nodes,
            }

        persist_message_and_call_log(
            self.session,
            task_id=task_id,
            workflow_definition_id=workflow_definition.id or 0,
            node_id=node_id,
            node_type=node_type,
            call_kind=MessageType.TOOL,
            content=f"Human approval rejected for node {node_id}",
            telemetry=CallTelemetry(
                latency_ms=measure_latency_ms(started_at),
                call_metadata={
                    "approved": False,
                    "comment": comment,
                    "approval_prompt": approval_prompt,
                    "parents": parents,
                },
            ),
        )
        completed_nodes.append(node_id)
        return {
            "executed_nodes": executed_nodes,
            "completed_nodes": completed_nodes,
            "terminated": True,
            "final_status": "REJECTED",
        }

    def _register_approval_interrupt(
        self,
        *,
        task_id: int,
        workflow_definition_id: int,
        thread_id: str,
        interrupt_id: str,
        interrupt_value: dict[str, Any],
    ) -> None:
        approval_prompt = str(interrupt_value.get("approval_prompt", "Approval required"))
        node_id = str(interrupt_value.get("node_id", "approval-node"))
        state_json = _json_dumps(interrupt_value.get("state", {}))

        approval_request = ApprovalRequest(
            task_id=task_id,
            workflow_definition_id=workflow_definition_id,
            node_id=node_id,
            interrupt_id=interrupt_id,
            thread_id=thread_id,
            approval_prompt=approval_prompt,
            state_json=state_json,
            status=ApprovalStatus.PENDING,
        )
        self.session.add(approval_request)
        self.session.commit()
        self.session.refresh(approval_request)

        persist_message_and_call_log(
            self.session,
            task_id=task_id,
            workflow_definition_id=workflow_definition_id,
            node_id=node_id,
            node_type=WorkflowNodeType.APPROVAL,
            call_kind=MessageType.TOOL,
            content=f"Awaiting human approval: {approval_prompt}",
            telemetry=CallTelemetry(
                call_metadata={
                    "interrupt_id": interrupt_id,
                    "thread_id": thread_id,
                    "approval_prompt": approval_prompt,
                    "state_json": state_json,
                },
            ),
        )

    def _update_approval_request(self, approval_request: ApprovalRequest, **fields: Any) -> None:
        for key, value in fields.items():
            setattr(approval_request, key, value)
        self.session.add(approval_request)
        self.session.commit()

    def _execute_agent_tools(
        self,
        *,
        task_id: int,
        workflow_definition: WorkflowDefinition,
        node_id: str,
        agent: Agent,
        input_text: str,
        parent_nodes: list[str],
    ) -> str:
        names = [name.strip() for name in (agent.tool_names or "").split(",") if name.strip()]
        if not names:
            return ""

        chunks: list[str] = []
        for tool_name in names:
            started_at = perf_counter()
            output = execute_tool(
                self.session,
                tool_name=tool_name,
                input_text=input_text,
                tool_config={},
                context={
                    "task_id": task_id,
                    "workflow_definition_id": workflow_definition.id,
                    "node_id": node_id,
                    "agent_id": agent.id,
                    "parents": parent_nodes,
                },
            )
            telemetry = CallTelemetry(
                latency_ms=measure_latency_ms(started_at),
                call_metadata={
                    "tool_name": tool_name,
                    "invoked_by": "agent",
                    "agent_id": agent.id,
                    "node_id": node_id,
                    "parents": parent_nodes,
                },
            )
            persist_message_and_call_log(
                self.session,
                task_id=task_id,
                workflow_definition_id=workflow_definition.id or 0,
                node_id=f"{node_id}:tool:{tool_name}",
                node_type=WorkflowNodeType.TOOL,
                call_kind=MessageType.TOOL,
                content=output,
                telemetry=telemetry,
            )
            chunks.append(f"[{tool_name}] {output}")

        return "\n".join(chunks)
