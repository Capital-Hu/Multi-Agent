from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from sqlmodel import Field, SQLModel


class MessageType(str, Enum):
    LLM = "LLM"
    USER = "USER"
    TOOL = "TOOL"


class ToolRuntime(str, Enum):
    BUILTIN = "builtin"
    CUSTOM_PYTHON = "custom_python"


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class WorkflowNodeType(str, Enum):
    AGENT = "agent"
    TOOL = "tool"
    APPROVAL = "approval"
    END = "end"


class ApprovalStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class AgentBase(SQLModel):
    name: str = Field(index=True, unique=True)
    persona_prompt: str
    tool_names: str = ""


class Agent(AgentBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)


class AgentCreate(AgentBase):
    pass


class AgentUpdate(SQLModel):
    name: Optional[str] = None
    persona_prompt: Optional[str] = None
    tool_names: Optional[str] = None


class ToolBase(SQLModel):
    name: str = Field(index=True, unique=True)
    description: str = ""
    runtime: ToolRuntime = Field(default=ToolRuntime.BUILTIN)
    code: str = ""
    enabled: bool = True


class Tool(ToolBase, table=True):
    __tablename__ = "tool"

    id: Optional[int] = Field(default=None, primary_key=True)


class ToolCreate(ToolBase):
    pass


class ToolUpdate(SQLModel):
    name: Optional[str] = None
    description: Optional[str] = None
    runtime: Optional[ToolRuntime] = None
    code: Optional[str] = None
    enabled: Optional[bool] = None


class WorkflowDefinitionBase(SQLModel):
    name: str = Field(index=True, unique=True)
    description: str = ""
    graph_json: str


class WorkflowDefinition(WorkflowDefinitionBase, table=True):
    __tablename__ = "workflow_definition"

    id: Optional[int] = Field(default=None, primary_key=True)


class WorkflowDefinitionCreate(WorkflowDefinitionBase):
    pass


class WorkflowDefinitionUpdate(SQLModel):
    name: Optional[str] = None
    description: Optional[str] = None
    graph_json: Optional[str] = None


class TaskBase(SQLModel):
    user_query: str
    workflow_definition_id: Optional[int] = Field(default=None, foreign_key="workflow_definition.id")


class Task(TaskBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    status: TaskStatus = Field(default=TaskStatus.PENDING)


class TaskCreate(TaskBase):
    status: TaskStatus = TaskStatus.PENDING


class TaskUpdate(SQLModel):
    user_query: Optional[str] = None
    status: Optional[TaskStatus] = None
    workflow_definition_id: Optional[int] = None


class MessageBase(SQLModel):
    task_id: int = Field(foreign_key="task.id", index=True)
    sender_agent_id: Optional[int] = Field(default=None, foreign_key="agent.id")
    content: str
    type: MessageType
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    call_metadata: str = "{}"


class Message(MessageBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class MessageCreate(MessageBase):
    pass


class CallLog(SQLModel, table=True):
    __tablename__ = "call_log"

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="task.id", index=True)
    workflow_definition_id: Optional[int] = Field(default=None, foreign_key="workflow_definition.id")
    node_id: str = Field(index=True)
    node_type: WorkflowNodeType
    call_kind: MessageType
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    call_metadata: str = "{}"
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class ApprovalRequest(SQLModel, table=True):
    __tablename__ = "approval_request"

    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="task.id", index=True)
    workflow_definition_id: int = Field(foreign_key="workflow_definition.id", index=True)
    node_id: str = Field(index=True)
    interrupt_id: str = Field(index=True)
    thread_id: str = Field(index=True)
    approval_prompt: str
    state_json: str = "{}"
    status: ApprovalStatus = Field(default=ApprovalStatus.PENDING, index=True)
    decision_comment: str = ""
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    resolved_at: Optional[datetime] = None
