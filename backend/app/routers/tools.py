from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.db import get_session
from app.models import Tool, ToolCreate, ToolUpdate
from app.services.tool_runtime import default_tool_specs, seed_default_tools

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("/defaults")
def list_default_tool_specs() -> list[dict[str, str]]:
    return default_tool_specs()


@router.post("/seed")
def seed_tools(session: Session = Depends(get_session)) -> dict[str, bool]:
    seed_default_tools(session)
    return {"ok": True}


@router.post("/", response_model=Tool)
def create_tool(payload: ToolCreate, session: Session = Depends(get_session)):
    existing = session.exec(select(Tool).where(Tool.name == payload.name)).first()
    if existing:
        raise HTTPException(status_code=400, detail="Tool name already exists")

    tool = Tool.model_validate(payload)
    session.add(tool)
    session.commit()
    session.refresh(tool)
    return tool


@router.get("/", response_model=list[Tool])
def list_tools(session: Session = Depends(get_session)):
    seed_default_tools(session)
    return session.exec(select(Tool).order_by(Tool.id)).all()


@router.get("/{tool_id}", response_model=Tool)
def get_tool(tool_id: int, session: Session = Depends(get_session)):
    tool = session.get(Tool, tool_id)
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")
    return tool


@router.put("/{tool_id}", response_model=Tool)
def update_tool(tool_id: int, payload: ToolUpdate, session: Session = Depends(get_session)):
    tool = session.get(Tool, tool_id)
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")

    patch = payload.model_dump(exclude_unset=True)
    if "name" in patch and patch["name"] != tool.name:
        existing = session.exec(select(Tool).where(Tool.name == patch["name"])).first()
        if existing:
            raise HTTPException(status_code=400, detail="Tool name already exists")

    for key, value in patch.items():
        setattr(tool, key, value)

    session.add(tool)
    session.commit()
    session.refresh(tool)
    return tool


@router.delete("/{tool_id}")
def delete_tool(tool_id: int, session: Session = Depends(get_session)):
    tool = session.get(Tool, tool_id)
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")

    session.delete(tool)
    session.commit()
    return {"ok": True}
