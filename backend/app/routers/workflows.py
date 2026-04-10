from __future__ import annotations
from threading import Thread

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.db import engine, get_session
from app.models import Task, TaskCreate, WorkflowDefinition, WorkflowDefinitionCreate, WorkflowDefinitionUpdate
from app.services.workflow_graph_runner import WorkflowGraphRunner

router = APIRouter(prefix="/workflows", tags=["workflows"])


class RunWorkflowRequest(BaseModel):
    user_query: str


@router.post("/", response_model=WorkflowDefinition)
def create_workflow_definition(payload: WorkflowDefinitionCreate, session: Session = Depends(get_session)):
    workflow_definition = WorkflowDefinition.model_validate(payload)
    session.add(workflow_definition)
    session.commit()
    session.refresh(workflow_definition)
    return workflow_definition


@router.get("/", response_model=list[WorkflowDefinition])
def list_workflow_definitions(session: Session = Depends(get_session)):
    return session.exec(select(WorkflowDefinition).order_by(WorkflowDefinition.id.desc())).all()


@router.get("/{workflow_definition_id}", response_model=WorkflowDefinition)
def get_workflow_definition(workflow_definition_id: int, session: Session = Depends(get_session)):
    workflow_definition = session.get(WorkflowDefinition, workflow_definition_id)
    if not workflow_definition:
        raise HTTPException(status_code=404, detail="Workflow definition not found")
    return workflow_definition


@router.put("/{workflow_definition_id}", response_model=WorkflowDefinition)
def update_workflow_definition(
    workflow_definition_id: int,
    payload: WorkflowDefinitionUpdate,
    session: Session = Depends(get_session),
):
    workflow_definition = session.get(WorkflowDefinition, workflow_definition_id)
    if not workflow_definition:
        raise HTTPException(status_code=404, detail="Workflow definition not found")

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(workflow_definition, key, value)

    session.add(workflow_definition)
    session.commit()
    session.refresh(workflow_definition)
    return workflow_definition


@router.delete("/{workflow_definition_id}")
def delete_workflow_definition(workflow_definition_id: int, session: Session = Depends(get_session)):
    workflow_definition = session.get(WorkflowDefinition, workflow_definition_id)
    if not workflow_definition:
        raise HTTPException(status_code=404, detail="Workflow definition not found")
    session.delete(workflow_definition)
    session.commit()
    return {"ok": True}


@router.post("/{workflow_definition_id}/run")
def run_workflow_definition(
    workflow_definition_id: int,
    payload: RunWorkflowRequest,
):
    with Session(engine) as session:
        workflow_definition = session.get(WorkflowDefinition, workflow_definition_id)
        if not workflow_definition:
            raise HTTPException(status_code=404, detail="Workflow definition not found")

        task = Task(user_query=payload.user_query, workflow_definition_id=workflow_definition_id)
        session.add(task)
        session.commit()
        session.refresh(task)
        task_id = task.id

    def _run() -> None:
        with Session(engine) as local_session:
            runner = WorkflowGraphRunner(local_session)
            runner.run_workflow(task_id=task_id, workflow_definition_id=workflow_definition_id)

    Thread(target=_run, daemon=True).start()
    return {"ok": True, "task_id": task_id, "workflow_definition_id": workflow_definition_id}
