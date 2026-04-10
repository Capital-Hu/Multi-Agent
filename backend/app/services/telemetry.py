from __future__ import annotations

import json
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from langchain_core.messages import BaseMessage
from sqlmodel import Session

from app.models import CallLog, Message, MessageType, WorkflowNodeType


def _safe_json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, default=str)


def extract_token_usage(message: BaseMessage) -> tuple[int, int]:
    usage = getattr(message, "usage_metadata", None) or {}
    input_tokens = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
    if input_tokens == 0 and output_tokens == 0:
        response_metadata = getattr(message, "response_metadata", None) or {}
        token_usage = response_metadata.get("token_usage") or {}
        input_tokens = int(token_usage.get("prompt_tokens") or 0)
        output_tokens = int(token_usage.get("completion_tokens") or 0)
    return input_tokens, output_tokens


@dataclass
class CallTelemetry:
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    call_metadata: dict[str, Any] = field(default_factory=dict)


def persist_message_and_call_log(
    session: Session,
    *,
    task_id: int,
    workflow_definition_id: int | None,
    node_id: str,
    node_type: WorkflowNodeType,
    call_kind: MessageType,
    content: str,
    sender_agent_id: int | None = None,
    telemetry: CallTelemetry | None = None,
) -> Message:
    telemetry = telemetry or CallTelemetry()
    message = Message(
        task_id=task_id,
        sender_agent_id=sender_agent_id,
        content=content,
        type=call_kind,
        input_tokens=telemetry.input_tokens,
        output_tokens=telemetry.output_tokens,
        latency_ms=telemetry.latency_ms,
        call_metadata=_safe_json_dumps(telemetry.call_metadata),
    )
    session.add(message)
    session.commit()
    session.refresh(message)

    session.add(
        CallLog(
            task_id=task_id,
            workflow_definition_id=workflow_definition_id,
            node_id=node_id,
            node_type=node_type,
            call_kind=call_kind,
            input_tokens=telemetry.input_tokens,
            output_tokens=telemetry.output_tokens,
            latency_ms=telemetry.latency_ms,
            call_metadata=_safe_json_dumps(telemetry.call_metadata),
        )
    )
    session.commit()
    return message


def measure_latency_ms(start_time: float) -> int:
    return int((perf_counter() - start_time) * 1000)