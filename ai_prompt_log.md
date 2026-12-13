# AI scaffold and review

## Initial prompt

Draft a directed ReAct state graph for a fictional event streaming operations
desk. Add typed state, a checkpoint per thread, and six-cycle and repeated-call
limits. Have the graph interrupt before any simulated scaling or payment.
Include approval, safe rejection, and a web inspector. All tool data and side
effects must stay inside the simulation.

The [scaffold excerpt](audit/initial_draft.py.txt) records the early hashing and
approval routing design used for the review.

## Finding 1 - Raw dictionary strings made fingerprints unstable

Equivalent arguments can have different dictionary insertion orders. The
preliminary hash could treat a repeated request as a different action.

```diff
- digest = sha256(f"{name}:{args}".encode()).hexdigest()
+ payload = json.dumps([name.strip(), args], sort_keys=True, separators=(",", ":"))
+ digest = sha256(payload.encode("utf-8")).hexdigest()
```

The circuit breaker fingerprints validated arguments. The tests reverse the
key order and compare the hashes. The repeated request test also shows that
the second identical call stops before execution.

## Finding 2 - Returning directly to the agent after denial allowed reapproval loops

The first design gave the agent another chance to ask for an action after a
human had denied it. It also appended the denial in place.

```diff
- state["messages"].append({"role": "tool", "content": "Denied"})
- return "agent_node"
+ updated = {**state, "messages": message(state, "tool", "Human rejected the pending action.")}
+ # Route via abort_recovery, clear the ticket and remaining calls, then END.
```

The final graph treats denial as terminal for the current turn. It preserves
the denial in conversation memory and returns a clear cancellation. The
rejection test verifies that the ledger stays unchanged and no new approval
appears.

## Finding 3 - Separate writes could race during approval

A pending ticket is consumed inside the same SQLite transaction that records
the simulated effect and saves the resumed checkpoint. An exact ticket ID,
thread ID, and approved fingerprint are checked before execution. Two
concurrent approval requests exercise the race. One commits, and the stale
request receives a conflict. Another test recreates the checkpointer and
resumes the saved ticket from disk.
