import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session

from app.db import create_db_and_tables, engine
from app.routers.approvals import router as approvals_router
from app.routers.agents import router as agents_router
from app.routers.tasks import router as tasks_router
from app.routers.tools import router as tools_router
from app.routers.workflows import router as workflows_router
from app.services.tool_runtime import seed_default_tools


def _load_env_file() -> None:
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_env_file()

app = FastAPI(title="Multi-Agent Orchestrator")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    create_db_and_tables()
    with Session(engine) as session:
        seed_default_tools(session)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(agents_router)
app.include_router(tools_router)
app.include_router(approvals_router)
app.include_router(tasks_router)
app.include_router(workflows_router)
