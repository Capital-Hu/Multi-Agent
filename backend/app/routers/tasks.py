import json
from datetime import datetime
from threading import Thread

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.db import engine, get_session
from app.models import CallLog, Message, Task, TaskCreate, TaskUpdate
from app.services.multi_agent_runner import MultiAgentRunner

router = APIRouter(prefix="/tasks", tags=["tasks"])


class RunTaskPayload(BaseModel):
    ordered_agent_ids: list[int]


class TraceSpan(BaseModel):
    id: int
    label: str
    node_id: str
    node_type: str
    call_kind: str
    start_ms: int
    duration_ms: int
    input_tokens: int
    output_tokens: int
    latency_ms: int
    call_metadata: str
    parent_nodes: list[str]
    created_at: datetime


@router.post("/", response_model=Task)
def create_task(payload: TaskCreate, session: Session = Depends(get_session)):
    task = Task.model_validate(payload)
    session.add(task)
    session.commit()
    session.refresh(task)
    return task


@router.get("/", response_model=list[Task])
def list_tasks(session: Session = Depends(get_session)):
    return session.exec(select(Task).order_by(Task.id.desc())).all()


@router.get("/{task_id}", response_model=Task)
def get_task(task_id: int, session: Session = Depends(get_session)):
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.put("/{task_id}", response_model=Task)
def update_task(task_id: int, payload: TaskUpdate, session: Session = Depends(get_session)):
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(task, key, value)

    session.add(task)
    session.commit()
    session.refresh(task)
    return task


@router.delete("/{task_id}")
def delete_task(task_id: int, session: Session = Depends(get_session)):
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    session.delete(task)
    session.commit()
    return {"ok": True}


@router.get("/{task_id}/messages", response_model=list[Message])
def list_task_messages(task_id: int, session: Session = Depends(get_session)):
    return session.exec(
        select(Message).where(Message.task_id == task_id).order_by(Message.id)
    ).all()


@router.get("/{task_id}/trace", response_model=list[TraceSpan])
def list_task_trace(task_id: int, session: Session = Depends(get_session)):
    call_logs = session.exec(
        select(CallLog).where(CallLog.task_id == task_id).order_by(CallLog.created_at, CallLog.id)
    ).all()
    if not call_logs:
        return []

    base_time = min(log.created_at for log in call_logs)
    spans: list[TraceSpan] = []
    for log in call_logs:
        metadata = json.loads(log.call_metadata or "{}")
        parent_nodes = metadata.get("parents") or []
        label = metadata.get("approval_prompt") or metadata.get("tool_name") or metadata.get("node", {}).get("data", {}).get("label") or log.node_id
        start_ms = int((log.created_at - base_time).total_seconds() * 1000) - int(log.latency_ms)
        if start_ms < 0:
            start_ms = 0
        spans.append(
            TraceSpan(
                id=log.id or 0,
                label=str(label),
                node_id=log.node_id,
                node_type=log.node_type.value if hasattr(log.node_type, "value") else str(log.node_type),
                call_kind=log.call_kind.value if hasattr(log.call_kind, "value") else str(log.call_kind),
                start_ms=start_ms,
                duration_ms=log.latency_ms,
                input_tokens=log.input_tokens,
                output_tokens=log.output_tokens,
                latency_ms=log.latency_ms,
                call_metadata=log.call_metadata,
                parent_nodes=[str(item) for item in parent_nodes],
                created_at=log.created_at,
            )
        )
    return spans


@router.post("/{task_id}/run")
def run_task(task_id: int, payload: RunTaskPayload):
    ordered_agent_ids = list(payload.ordered_agent_ids)

    def _run() -> None:
        with Session(engine) as local_session:
            runner = MultiAgentRunner(local_session)
            runner.run_task(task_id=task_id, ordered_agent_ids=ordered_agent_ids)

    Thread(target=_run, daemon=True).start()
    return {"ok": True, "task_id": task_id}
