from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from src.graph import Graph
from src.store import Checkpointer, Conflict

SCALE = "Scale livestream-ingest to 8 replicas."
TRANSFER = "Transfer $1,500 to V-8812."

def test_sensitive_action_checkpoints_before_mutation(graph, thread):
    state = graph.submit(thread, SCALE)
    assert state["next"] == "human_approval_gate" and state["outcome"] == "paused"
    assert state["replicas"] == 4 and state["simulated_writes"] == []
    assert graph.store.read(thread)["pending_approval"] == state["pending_approval"]
    with pytest.raises(Conflict):
        graph.submit(thread, "Check the balance.")

def test_approval_after_restarting_graph_and_store(graph, thread):
    pending = graph.submit(thread, SCALE)
    reopened = Graph(Checkpointer(graph.store.path))
    result = reopened.resume(thread, pending["pending_approval"]["ticket_id"], "APPROVED")
    assert result["next"] == "END" and result["replicas"] == 8
    assert [row["tool"] for row in result["simulated_writes"]] == ["scale_kubernetes_cluster"]
    assert result["pending_approval"] is None

def test_human_rejection_ends_turn_without_retry(graph, thread):
    pending = graph.submit(thread, TRANSFER)
    result = graph.resume(thread, pending["pending_approval"]["ticket_id"], "REJECTED")
    assert result["outcome"] == "rejected" and result["next"] == "END"
    assert result["balance_cents"] == 500_000 and not result["simulated_writes"]
    assert result["trace"][-1]["node"] == "abort_recovery"
    assert "cancelled" in result["messages"][-1]["content"]

def test_concurrent_duplicate_approval_applies_only_once(graph, thread):
    pending = graph.submit(thread, TRANSFER)
    ticket_id = pending["pending_approval"]["ticket_id"]
    def approve():
        try:
            return graph.resume(thread, ticket_id, "APPROVED")["outcome"]
        except Conflict:
            return "conflict"
    with ThreadPoolExecutor(max_workers=2) as pool:
        states = [pool.submit(approve) for _ in range(2)]
        assert sorted(job.result() for job in states) == ["complete", "conflict"]
    saved = graph.store.read(thread)
    assert saved["balance_cents"] == 350_000 and len(saved["simulated_writes"]) == 1

def test_wrong_thread_cannot_resume_ticket(graph, thread):
    pending = graph.submit(thread, SCALE)
    with pytest.raises(Conflict):
        graph.resume(str(uuid4()), pending["pending_approval"]["ticket_id"], "APPROVED")
    assert graph.store.read(thread)["replicas"] == 4

def test_each_sensitive_action_requires_a_separate_ticket(graph, thread):
    pending = graph.submit(thread, SCALE + " Then " + TRANSFER)
    first = pending["pending_approval"]["ticket_id"]
    next_state = graph.resume(thread, first, "APPROVED")
    assert next_state["replicas"] == 8 and next_state["balance_cents"] == 500_000
    second = next_state["pending_approval"]["ticket_id"]
    assert second != first
    denied = graph.resume(thread, second, "REJECTED")
    assert denied["balance_cents"] == 500_000 and denied["replicas"] == 8
