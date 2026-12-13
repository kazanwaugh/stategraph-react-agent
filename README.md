# Live Event Ops Desk

A Week 8 state-graph demonstration for a fictional livestream production crew.
It checks service health and account balances, and pauses before scaling a
simulated service or recording a simulated vendor payment. Neither action
connects to infrastructure or financial systems.

## Graph architecture

```mermaid
stateDiagram-v2
    [*] --> agent_node: User request
    agent_node --> circuit_breaker: Proposed tool
    agent_node --> error_node: Six-cycle bound
    agent_node --> [*]: Answer
    circuit_breaker --> error_node: Invalid or repeated call
    circuit_breaker --> tool_executor: Safe tool
    circuit_breaker --> human_approval_gate: Sensitive tool
    human_approval_gate --> Paused: Persist ticket and checkpoint
    Paused --> tool_executor: Matching approval
    Paused --> abort_recovery: Human rejection
    tool_executor --> agent_node: Tool observation
    tool_executor --> error_node: Validation or policy failure
    error_node --> [*]: Safe termination
    abort_recovery --> [*]: Report cancellation
```

`AgentState` in `src/state.py` keeps the thread UUID, recent messages, selected
tool, cycle count, executed hashes, pending ticket, decision, and simulated
ledger. `graph.py` defines the finite transitions, checks each edge, and
advances until a pause or an end. The inspector shows the active continuation,
prior transitions, and the current checkpoint as JSON.

| Tool | Risk | Function |
| --- | --- | --- |
| `query_service_metrics(service_name)` | Safe | Read synthetic service metrics |
| `check_billing_balance(account_id)` | Safe | Read the thread's simulated balance |
| `scale_kubernetes_cluster(service_name, replica_count)` | Sensitive | Set fictional replica count |
| `execute_wire_transfer(recipient_id, amount_cents)` | Sensitive | Record fictional transfer using integer cents |
| `diagnostic_failure(probe)` | Safe workbench tool | Return a controlled failure |

## Checkpoints and approval

1. The host validates a proposed tool, hashes its name and canonical arguments,
   and checks for a consecutive repeat.
2. A sensitive action stops at the human gate with a unique ticket and the
   exact tool arguments. The checkpoint commits before the operator sees it.
3. The client submits the ticket ID on the same thread. The runtime authorizes
   the exact saved fingerprint before invoking a simulated write. Every
   sensitive action has its own ticket.
4. SQLite saves the simulated effect and the ticket consumption together.
   Reused or mismatched tickets receive a conflict. Rejection ends the turn
   through `abort_recovery` and records a denial.
5. Identical diagnostics stop before the duplicate executes. Distinct failures
   stop at six reasoning cycles. These are independently selectable checks.

This is a localhost demo. Thread UUIDs isolate state for testing. Hosting a
multi-user deployment would require authenticated users, thread ownership,
and server-side authorization. SQLite stores demo effects in the same
transaction as the checkpoint. A real external action would need its own
idempotency and reconciliation design.

## Run with Docker on port 8503

```sh
docker compose up --build
```

Open http://localhost:8503. The container runs as a non-root user.
A named volume retains the SQLite checkpoint across container restarts.

In a second Terminal tab in this project:

```sh
docker compose exec ops /app/.venv/bin/python -m pytest -v
```

## Run with uv

Python 3.11 or newer is supported. The project pins 3.12 for reproducibility.

```sh
uv sync --locked
uv run --locked uvicorn src.app:app --port 8503
uv run --locked pytest -v
```

Select **Offline simulation** to use the deterministic sample planner.
The optional OpenAI planner proposes a bounded JSON tool plan. To enable
it, copy `.env.example` to `.env`, set `OPENAI_API_KEY`, restart the app,
and choose **OpenAI planner**. The local graph validates and gates either
planner's requests. The demos and tests use offline mode.

## Demo sequence

Click **Metrics**, then **Run request**. Click **Follow-up**, then **Run request**
on the same thread. Next, propose **Scale** and approve the ticket. Propose
**Transfer** and reject the new ticket. Open the circuit breaker workbench
and try **Repeat identical call** and **Try distinct calls**.

See [the AI prompt and audit](ai_prompt_log.md) for the code changes. The
[recording and submission checklist](docs/recording.md) summarizes the required
handoff.
