"""Four narrow tools against fictional, thread-local demo data."""
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.state import AgentState, ToolCall

class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class ServiceArgs(Arguments):
    service_name: Literal["livestream-ingest", "ticketing-api"]

class BillingArgs(Arguments):
    account_id: Literal["DEMO-LIVE"]

class ScaleArgs(ServiceArgs):
    replica_count: int = Field(ge=1, le=20)

class TransferArgs(Arguments):
    recipient_id: Literal["V-8812"]
    amount_cents: int = Field(ge=1, le=500_000)

class DiagnosticArgs(Arguments):
    probe: int = Field(ge=1, le=6)

SCHEMAS = {
    "query_service_metrics": ServiceArgs,
    "check_billing_balance": BillingArgs,
    "scale_kubernetes_cluster": ScaleArgs,
    "execute_wire_transfer": TransferArgs,
    "diagnostic_failure": DiagnosticArgs,
}
RISKS = {
    "scale_kubernetes_cluster": "HIGH · Simulated infrastructure mutation",
    "execute_wire_transfer": "HIGH · Simulated financial action",
}

def dollars(cents: int) -> str:
    return f"${Decimal(cents) / 100:,.2f}"

def cents(value: str) -> int:
    try:
        amount = Decimal(value.replace(",", ""))
        if not amount.is_finite() or not 0 < amount <= 5000 or amount * 100 != (amount * 100).to_integral_value():
            raise ValueError
        return int(amount * 100)
    except (InvalidOperation, ValueError):
        raise ValueError("Enter a simulated amount from $0.01 through $5,000.00.") from None

def validate_call(call: ToolCall) -> ToolCall:
    schema = SCHEMAS.get(call["name"])
    if schema is None:
        raise ValueError("Unknown tool.")
    try:
        arguments = schema.model_validate(call["args"])
    except ValidationError:
        raise ValueError("The proposed tool arguments failed validation.") from None
    return ToolCall(name=call["name"], args=arguments.model_dump())

def apply(state: AgentState, call: ToolCall, ticket_id: str | None) -> tuple[str, dict]:
    """Return a new observation and state updates. Effects only touch the demo ledger."""
    name, args = call["name"], call["args"]
    if name == "query_service_metrics":
        service = str(args["service_name"])
        basis_points = 720 if service == "livestream-ingest" else 110
        error = f"{basis_points / 100:g}%"
        replicas = state["replicas"] if service == "livestream-ingest" else 2
        return (f"{service} has a {error} error rate and {replicas} replicas (simulated).",
                {"last_service": service, "last_error_bps": basis_points})
    if name == "check_billing_balance":
        return f"DEMO-LIVE balance is {dollars(state['balance_cents'])} (simulated).", {}
    if name == "diagnostic_failure":
        return f"Diagnostic probe {args['probe']} returned a controlled test error.", {}
    if ticket_id is None:
        raise ValueError("A matching approval ticket is required.")
    if name == "scale_kubernetes_cluster":
        if args["service_name"] != "livestream-ingest":
            raise ValueError("Only the livestream-ingest demo service can be scaled.")
        count = int(args["replica_count"])
        delta = {"replicas": count}
        outcome = f"Simulated scaling completed. livestream-ingest now has {count} replicas."
    else:
        amount = int(args["amount_cents"])
        if amount > state["balance_cents"]:
            raise ValueError("Insufficient simulated balance.")
        delta = {"balance_cents": state["balance_cents"] - amount}
        outcome = f"Recorded a simulated {dollars(amount)} transfer to {args['recipient_id']}."
    delta["simulated_writes"] = [*state["simulated_writes"],
                                {"ticket_id": ticket_id, "tool": name, "args": args}][-60:]
    return outcome, delta
