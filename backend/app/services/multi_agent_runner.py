from __future__ import annotations

import os
from time import perf_counter
from typing import Iterable

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from sqlmodel import Session, select

from app.models import Agent, Message, MessageType, Task, TaskStatus, WorkflowNodeType
from app.services.telemetry import CallTelemetry, extract_token_usage, measure_latency_ms, persist_message_and_call_log
from app.services.tool_runtime import execute_tool


class MultiAgentRunner:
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

    def run_task(self, task_id: int, ordered_agent_ids: Iterable[int]) -> None:
        task = self.session.get(Task, task_id)
        if not task:
            return

        try:
            task.status = TaskStatus.RUNNING
            self.session.add(task)
            self.session.commit()

            llm = self._get_llm()

            existing_user_message = self.session.exec(
                select(Message).where(Message.task_id == task_id, Message.type == MessageType.USER)
            ).first()
            if not existing_user_message:
                persist_message_and_call_log(
                    self.session,
                    task_id=task_id,
                    workflow_definition_id=task.workflow_definition_id,
                    node_id="sequential-input",
                    node_type=WorkflowNodeType.END,
                    call_kind=MessageType.USER,
                    content=task.user_query,
                    telemetry=CallTelemetry(call_metadata={"source": "sequential-runner"}),
                )

            for agent_id in ordered_agent_ids:
                agent = self.session.get(Agent, agent_id)
                if not agent:
                    continue

                history = self.session.exec(
                    select(Message).where(Message.task_id == task_id).order_by(Message.id)
                ).all()

                history_text = "\n".join(
                    [
                        f"[{msg.type}] agent={msg.sender_agent_id or 'user'}: {msg.content}"
                        for msg in history
                    ]
                )
                latest_message = history[-1] if history else None
                tool_outputs = self._execute_agent_tools(
                    task_id=task_id,
                    agent=agent,
                    input_text=latest_message.content if latest_message else task.user_query,
                )

                started_at = perf_counter()
                response = llm.invoke(
                    [
                        SystemMessage(
                            content=(
                                "You are participating in a multi-agent pipeline. "
                                "Respond concisely and build on previous context.\n\n"
                                f"Persona prompt:\n{agent.persona_prompt}\n\n"
                                f"Available tools: {agent.tool_names or 'None'}"
                            )
                        ),
                        HumanMessage(
                            content=(
                                f"User original query:\n{task.user_query}\n\n"
                                f"Conversation history:\n{history_text}\n\n"
                                f"Tool outputs:\n{tool_outputs or 'No tool output'}\n\n"
                                "Now provide your agent response."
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
                        "usage_metadata": getattr(response, "usage_metadata", None),
                        "response_metadata": getattr(response, "response_metadata", None),
                    },
                )
                persist_message_and_call_log(
                    self.session,
                    task_id=task_id,
                    workflow_definition_id=task.workflow_definition_id,
                    node_id=f"agent-{agent.id}",
                    node_type=WorkflowNodeType.AGENT,
                    call_kind=MessageType.LLM,
                    content=response.content,
                    sender_agent_id=agent.id,
                    telemetry=telemetry,
                )

            task.status = TaskStatus.COMPLETED
            self.session.add(task)
            self.session.commit()
        except Exception as exc:
            persist_message_and_call_log(
                self.session,
                task_id=task_id,
                workflow_definition_id=task.workflow_definition_id,
                node_id="sequential-error",
                node_type=WorkflowNodeType.END,
                call_kind=MessageType.TOOL,
                content=f"Runner failed: {exc}",
                telemetry=CallTelemetry(call_metadata={"error": str(exc)}),
            )
            task.status = TaskStatus.FAILED
            self.session.add(task)
            self.session.commit()

    def _execute_agent_tools(self, *, task_id: int, agent: Agent, input_text: str) -> str:
        names = [name.strip() for name in (agent.tool_names or "").split(",") if name.strip()]
        if not names:
            return ""

        outputs: list[str] = []
        for tool_name in names:
            started_at = perf_counter()
            tool_output = execute_tool(
                self.session,
                tool_name=tool_name,
                input_text=input_text,
                tool_config={},
                context={
                    "task_id": task_id,
                    "agent_id": agent.id,
                    "runner": "sequential",
                },
            )
            persist_message_and_call_log(
                self.session,
                task_id=task_id,
                workflow_definition_id=None,
                node_id=f"agent-{agent.id}:tool:{tool_name}",
                node_type=WorkflowNodeType.TOOL,
                call_kind=MessageType.TOOL,
                content=tool_output,
                telemetry=CallTelemetry(
                    latency_ms=measure_latency_ms(started_at),
                    call_metadata={
                        "tool_name": tool_name,
                        "invoked_by": "agent",
                        "agent_id": agent.id,
                    },
                ),
            )
            outputs.append(f"[{tool_name}] {tool_output}")

        return "\n".join(outputs)
