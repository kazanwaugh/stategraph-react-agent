"""Typed state persisted once per completed request or interrupt."""
from typing import Literal, TypedDict

class Message(TypedDict):
    role: Literal["user", "assistant", "tool"]
    content: str

class ToolCall(TypedDict):
    name: str
    args: dict[str, str | int]

class Approval(TypedDict):
    ticket_id: str
    call: ToolCall
    fingerprint: str
    risk: str

class Event(TypedDict):
    node: str
    detail: str
    iteration: int

class AgentState(TypedDict):
    thread_id: str
    messages: list[Message]
    iteration_count: int
    executed_tool_hashes: list[str]
    pending_approval: Approval | None
    approval_status: Literal["APPROVED", "REJECTED"] | None
    approved_fingerprint: str | None
    proposed: ToolCall | None
    remaining: list[ToolCall]
    trace: list[Event]
    next: str
    outcome: str
    prompt: str
    diagnostic: Literal["off", "repeat", "limit"]
    threshold_bps: int | None
    last_error_bps: int | None
    last_service: str | None
    operator_name: str | None
    observations: list[str]
    replicas: int
    balance_cents: int
    simulated_writes: list[dict]

def fresh(thread_id: str) -> AgentState:
    return AgentState(
        thread_id=thread_id, messages=[], iteration_count=0, executed_tool_hashes=[],
        pending_approval=None, approval_status=None, approved_fingerprint=None,
        proposed=None, remaining=[], trace=[], next="END", outcome="ready", prompt="",
        diagnostic="off", threshold_bps=None, last_error_bps=None, last_service=None,
        operator_name=None, observations=[],
        replicas=4, balance_cents=500_000, simulated_writes=[],
    )

def message(state: AgentState, role: Literal["user", "assistant", "tool"], content: str) -> list[Message]:
    return [*state["messages"], Message(role=role, content=content)][-24:]
