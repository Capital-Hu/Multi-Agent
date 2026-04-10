from __future__ import annotations

from datetime import datetime
from threading import Thread

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.db import engine, get_session
from app.models import ApprovalRequest, ApprovalStatus, Task, TaskStatus, WorkflowDefinition
from app.services.workflow_graph_runner import WorkflowGraphRunner

router = APIRouter(prefix="/approvals", tags=["approvals"])


class ApprovalDecisionRequest(BaseModel):
    approved: bool
    comment: str = ""


class ApprovalSummary(BaseModel):
    approval_id: int
    task_id: int
    workflow_definition_id: int
    workflow_name: str
    node_id: str
    approval_prompt: str
    thread_id: str
    task_status: TaskStatus
    user_query: str
    created_at: datetime
    state_json: str


@router.get("/pending", response_model=list[ApprovalSummary])
def list_pending_approvals(session: Session = Depends(get_session)):
    approvals = session.exec(
        select(ApprovalRequest).where(ApprovalRequest.status == ApprovalStatus.PENDING).order_by(ApprovalRequest.created_at.desc())
    ).all()
    results: list[ApprovalSummary] = []
    for approval in approvals:
        task = session.get(Task, approval.task_id)
        workflow_definition = session.get(WorkflowDefinition, approval.workflow_definition_id)
        if not task or not workflow_definition:
            continue
        results.append(
            ApprovalSummary(
                approval_id=approval.id or 0,
                task_id=approval.task_id,
                workflow_definition_id=approval.workflow_definition_id,
                workflow_name=workflow_definition.name,
                node_id=approval.node_id,
                approval_prompt=approval.approval_prompt,
                thread_id=approval.thread_id,
                task_status=task.status,
                user_query=task.user_query,
                created_at=approval.created_at,
                state_json=approval.state_json,
            )
        )
    return results


@router.get("/{approval_id}", response_model=ApprovalSummary)
def get_approval_detail(approval_id: int, session: Session = Depends(get_session)):
    approval = session.get(ApprovalRequest, approval_id)
    if not approval:
        raise HTTPException(status_code=404, detail="Approval request not found")
    task = session.get(Task, approval.task_id)
    workflow_definition = session.get(WorkflowDefinition, approval.workflow_definition_id)
    if not task or not workflow_definition:
        raise HTTPException(status_code=404, detail="Related task or workflow not found")
    return ApprovalSummary(
        approval_id=approval.id or 0,
        task_id=approval.task_id,
        workflow_definition_id=approval.workflow_definition_id,
        workflow_name=workflow_definition.name,
        node_id=approval.node_id,
        approval_prompt=approval.approval_prompt,
        thread_id=approval.thread_id,
        task_status=task.status,
        user_query=task.user_query,
        created_at=approval.created_at,
        state_json=approval.state_json,
    )


@router.post("/{approval_id}/decision")
def decide_approval(approval_id: int, payload: ApprovalDecisionRequest):
    with Session(engine) as session:
        approval = session.get(ApprovalRequest, approval_id)
        if not approval:
            raise HTTPException(status_code=404, detail="Approval request not found")
        if approval.status != ApprovalStatus.PENDING:
            raise HTTPException(status_code=400, detail="Approval request already resolved")

        approval.status = ApprovalStatus.APPROVED if payload.approved else ApprovalStatus.REJECTED
        approval.decision_comment = payload.comment
        approval.resolved_at = datetime.utcnow()
        task = session.get(Task, approval.task_id)
        if task:
            task.status = TaskStatus.RUNNING
        session.add(approval)
        if task:
            session.add(task)
        session.commit()
        approval_id_value = approval.id or approval_id

    def _resume() -> None:
        with Session(engine) as local_session:
            runner = WorkflowGraphRunner(local_session)
            runner.resume_approval(
                approval_request_id=approval_id_value,
                approved=payload.approved,
                comment=payload.comment,
            )

    Thread(target=_resume, daemon=True).start()
    return {"ok": True, "approval_id": approval_id_value, "approved": payload.approved}
