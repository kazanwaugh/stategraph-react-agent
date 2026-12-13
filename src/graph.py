"""Directed ReAct-style execution over a persisted state graph."""
from collections.abc import Callable
from uuid import uuid4

from src.circuit_breaker import MAX_ITERATIONS, fingerprint
from src.planner import Plan, call, offline
from src.state import AgentState, Approval, Event, message
from src.store import Checkpointer, Conflict
from src.tools import RISKS, apply, validate_call

NODE_EDGES = {
    "agent_node": {"circuit_breaker", "error_node", "END"},
    "circuit_breaker": {"human_approval_gate", "tool_executor", "error_node"},
    "human_approval_gate": {"tool_executor", "abort_recovery"},
    "tool_executor": {"agent_node", "error_node"},
    "abort_recovery": {"END"},
    "error_node": {"END"},
}

def step(state: AgentState, node: str, following: str, detail: str, **delta) -> AgentState:
    if following not in NODE_EDGES[node]:
        raise RuntimeError("Invalid graph edge.")
    event = Event(node=node, detail=detail, iteration=delta.get("iteration_count", state["iteration_count"]))
    return {**state, **delta, "next": following, "trace": [*state["trace"], event]}

def agent_node(state: AgentState) -> AgentState:
    count = state["iteration_count"]
    if count >= MAX_ITERATIONS:
        return step(state, "agent_node", "error_node", "Six-cycle limit reached.",
                    outcome="cycle_limit")
    if state["diagnostic"] != "off":
        index = 1 if state["diagnostic"] == "repeat" else count + 1
        selected = call("diagnostic_failure", probe=index)
        return step(state, "agent_node", "circuit_breaker", f"Selected diagnostic probe {index}.",
                    iteration_count=count+1, proposed=selected)
    if (state["threshold_bps"] is not None and state["last_error_bps"] is not None
            and state["last_error_bps"] <= state["threshold_bps"]):
        summary = " ".join(state["observations"] + ["The error rate did not exceed the threshold."])
        return step(state, "agent_node", "END", "Condition did not authorize proposing an action.",
                    outcome="complete", remaining=[], messages=message(state, "assistant", summary))
    if state["remaining"]:
        selected, *rest = state["remaining"]
        return step(state, "agent_node", "circuit_breaker", f"Selected {selected['name']}.",
                    iteration_count=count+1, proposed=selected, remaining=rest)
    answer = " ".join(state["observations"]) or "No action was required."
    return step(state, "agent_node", "END", "Summarized the recorded tool observations.",
                outcome="complete", messages=message(state, "assistant", answer))

def circuit_breaker(state: AgentState) -> AgentState:
    try:
        selected = validate_call(state["proposed"])
    except (TypeError, ValueError):
        return step(state, "circuit_breaker", "error_node", "Rejected invalid arguments.", outcome="invalid")
    digest = fingerprint(selected)
    previous = state["executed_tool_hashes"]
    if previous and previous[-1] == digest:
        return step(state, "circuit_breaker", "error_node", f"Repeated SHA-256 fingerprint {digest[:12]}.",
                    outcome="duplicate")
    target = "human_approval_gate" if selected["name"] in RISKS else "tool_executor"
    return step(state, "circuit_breaker", target, f"Validated tool fingerprint {digest[:12]}.",
                proposed=selected)

def human_approval_gate(state: AgentState) -> AgentState:
    selected = state["proposed"]
    ticket = Approval(ticket_id=uuid4().hex, call=selected, fingerprint=fingerprint(selected),
                      risk=RISKS[selected["name"]])
    # A paused node preserves its own continuation until a ticket decision arrives.
    return {**state, "pending_approval": ticket, "approval_status": None, "outcome": "paused",
            "trace": [*state["trace"], Event(node="human_approval_gate",
                detail="Checkpointed the exact proposed action and paused.",
                iteration=state["iteration_count"])]}

def tool_executor(state: AgentState) -> AgentState:
    selected = state["proposed"]
    digest = fingerprint(selected)
    sensitive = selected["name"] in RISKS
    ticket = state["pending_approval"]
    if sensitive and (state["approval_status"] != "APPROVED" or digest != state["approved_fingerprint"]
                      or not ticket or digest != ticket["fingerprint"]):
        return step(state, "tool_executor", "error_node", "Execution lacked matching approval.", outcome="invalid")
    try:
        result, changes = apply(state, selected, ticket["ticket_id"] if sensitive else None)
    except ValueError as exc:
        return step(state, "tool_executor", "error_node", str(exc), outcome="invalid")
    return step(state, "tool_executor", "agent_node", result, **changes, outcome="running",
                messages=message(state, "tool", result), proposed=None, pending_approval=None,
                approved_fingerprint=None, observations=[*state["observations"], result],
                executed_tool_hashes=[*state["executed_tool_hashes"], digest])

def error_node(state: AgentState) -> AgentState:
    labels = {"duplicate": "Circuit breaker stopped the repeated tool request.",
              "cycle_limit": "Circuit breaker stopped at the six-cycle limit.",
              "invalid": "Execution stopped because the proposed action could not be completed."}
    return step(state, "error_node", "END", "Ended the turn safely.",
                pending_approval=None, proposed=None, remaining=[], approved_fingerprint=None,
                messages=message(state, "assistant", labels.get(state["outcome"], "Stopped safely.")))

def abort_recovery(state: AgentState) -> AgentState:
    msg = "Authorization denied. The simulated action and any remaining actions in this turn were cancelled."
    updated = {**state, "messages": message(state, "tool", "Human rejected the pending action.")}
    return step(updated, "abort_recovery", "END", "Rejection ended the turn without a retry.",
                pending_approval=None, remaining=[], proposed=None, approved_fingerprint=None,
                outcome="rejected", messages=message(updated, "assistant", msg))

NODES = {
    "agent_node": agent_node, "circuit_breaker": circuit_breaker,
    "human_approval_gate": human_approval_gate, "tool_executor": tool_executor,
    "error_node": error_node, "abort_recovery": abort_recovery,
}

def traverse(state: AgentState) -> AgentState:
    for _ in range(MAX_ITERATIONS * 3 + 5):
        if state["next"] == "END" or state["outcome"] == "paused":
            return state
        state = NODES[state["next"]](state)
    return error_node({**state, "outcome": "cycle_limit"})

class Graph:
    def __init__(self, store: Checkpointer):
        self.store = store

    def submit(self, thread_id: str, prompt: str, diagnostic="off",
               planner: Callable[[AgentState, str], Plan] = offline) -> AgentState:
        # Model requests happen outside the SQLite write transaction.
        current = self.store.read(thread_id)
        if current["pending_approval"]:
            raise Conflict("Resolve the pending approval before starting another turn.")
        plan = planner(current, prompt) if diagnostic == "off" else Plan()
        def change(saved: AgentState) -> AgentState:
            if saved != current or saved["pending_approval"]:
                raise Conflict("The thread changed. Refresh and retry the request.")
            updated = {**saved, "prompt": prompt, "diagnostic": diagnostic, "next": "agent_node",
                       "outcome": "running", "trace": [], "iteration_count": 0,
                       "executed_tool_hashes": [], "approval_status": None, "approved_fingerprint": None,
                       "proposed": None, "remaining": list(plan.calls), "threshold_bps": plan.threshold_bps,
                       "last_error_bps": None,
                       "observations": [plan.answer] if plan.answer and not plan.calls else [],
                       "operator_name": plan.operator_name or saved["operator_name"],
                       "messages": message(saved, "user", prompt)}
            return traverse(updated)
        return self.store.update(thread_id, change)

    def resume(self, thread_id: str, ticket_id: str, decision: str) -> AgentState:
        def change(state: AgentState) -> AgentState:
            ticket = state["pending_approval"]
            if not ticket or ticket_id != ticket["ticket_id"] or state["next"] != "human_approval_gate":
                raise Conflict("That approval ticket is stale or belongs to another thread.")
            if decision not in ("APPROVED", "REJECTED"):
                raise ValueError("Choose approval or rejection.")
            approved = decision == "APPROVED"
            updated = step(state, "human_approval_gate", "tool_executor" if approved else "abort_recovery",
                           f"Operator selected {decision.lower()}.", outcome="running",
                           approval_status=decision,
                           approved_fingerprint=ticket["fingerprint"] if approved else None)
            return traverse(updated)
        return self.store.update(thread_id, change)
