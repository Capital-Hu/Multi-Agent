from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine

DATABASE_PATH = Path(__file__).resolve().parent.parent / "multi_agent.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"

engine = create_engine(DATABASE_URL, echo=False, connect_args={"check_same_thread": False})


def _column_exists(table_name: str, column_name: str) -> bool:
    with engine.connect() as connection:
        rows = connection.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    return any(str(row[1]) == column_name for row in rows)


def _table_exists(table_name: str) -> bool:
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name=:name"),
            {"name": table_name},
        ).fetchall()
    return len(rows) > 0


def run_migrations() -> None:
    if _table_exists("task") and not _column_exists("task", "workflow_definition_id"):
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE task ADD COLUMN workflow_definition_id INTEGER"))

    if _table_exists("message") and not _column_exists("message", "input_tokens"):
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE message ADD COLUMN input_tokens INTEGER DEFAULT 0"))

    if _table_exists("message") and not _column_exists("message", "output_tokens"):
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE message ADD COLUMN output_tokens INTEGER DEFAULT 0"))

    if _table_exists("message") and not _column_exists("message", "latency_ms"):
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE message ADD COLUMN latency_ms INTEGER DEFAULT 0"))

    if _table_exists("message") and not _column_exists("message", "call_metadata"):
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE message ADD COLUMN call_metadata TEXT DEFAULT '{}'"))

    if _table_exists("tool") and not _column_exists("tool", "description"):
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE tool ADD COLUMN description TEXT DEFAULT ''"))

    if _table_exists("tool") and not _column_exists("tool", "runtime"):
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE tool ADD COLUMN runtime TEXT DEFAULT 'builtin'"))

    if _table_exists("tool") and not _column_exists("tool", "code"):
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE tool ADD COLUMN code TEXT DEFAULT ''"))

    if _table_exists("tool") and not _column_exists("tool", "enabled"):
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE tool ADD COLUMN enabled BOOLEAN DEFAULT 1"))


def create_db_and_tables() -> None:
    SQLModel.metadata.create_all(engine)
    run_migrations()


def get_session():
    with Session(engine) as session:
        yield session
