import asyncio
from uuid import uuid4

import httpx

from src.app import create_app

def test_safe_tool_traversal(graph, thread):
    state = graph.submit(thread, "Check the error rate for livestream-ingest.")
    assert [e["node"] for e in state["trace"]] == [
        "agent_node", "circuit_breaker", "tool_executor", "agent_node"
    ]
    assert state["next"] == "END" and state["pending_approval"] is None
    assert "7.2%" in state["messages"][-1]["content"]

def test_multi_turn_thread_memory(graph, thread):
    graph.submit(thread, "My name is Alice.")
    result = graph.submit(thread, "What is my name?")
    assert "Alice" in result["messages"][-1]["content"]
    assert "Alice" not in graph.submit(str(uuid4()), "What is my name?")["messages"][-1]["content"]
    graph.submit(thread, "Check the error rate for ticketing-api.")
    assert "ticketing-api" in graph.submit(thread, "Check it again.")["messages"][-1]["content"]

def test_web_console_request_inspection_and_approval(tmp_path, thread):
    async def verify():
        transport = httpx.ASGITransport(app=create_app(tmp_path / "web.db"))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert "Live Event Ops Desk" in (await client.get("/")).text
            url = f"/api/threads/{thread}"
            pending = await client.post(f"{url}/requests", json={"prompt": "Scale livestream-ingest to 8 replicas."})
            assert pending.status_code == 200
            ticket = pending.json()["pending_approval"]["ticket_id"]
            assert (await client.get(url)).json()["replicas"] == 4
            result = await client.post(f"{url}/decisions", json={"ticket_id": ticket, "choice": "APPROVED"})
            assert result.status_code == 200
            assert result.json()["replicas"] == 8
            assert (await client.post(f"{url}/decisions", json={"ticket_id": ticket, "choice": "APPROVED"})).status_code == 409
    asyncio.run(verify())

def test_conditional_mutation_prompts_require_separate_action(graph, thread):
    state = graph.submit(thread, "If errors are high, scale livestream-ingest to 8 replicas.")
    assert state["pending_approval"] is None
    assert state["replicas"] == 4
    assert "separate" in state["messages"][-1]["content"]


def test_metrics_condition_controls_whether_an_approval_is_requested(graph, thread):
    prompt = "Check the error rate for livestream-ingest. If it is over {}%, scale it to 8 replicas."
    below = graph.submit(thread, prompt.format(8))
    assert below["next"] == "END" and below["pending_approval"] is None
    above = graph.submit(thread, prompt.format(5))
    assert above["next"] == "human_approval_gate" and above["last_error_bps"] == 720
    assert above["replicas"] == 4 and above["pending_approval"]["call"]["args"]["replica_count"] == 8
