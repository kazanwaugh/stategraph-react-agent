from src.circuit_breaker import fingerprint

def test_maximum_six_failed_cycles(graph, thread):
    result = graph.submit(thread, "Distinct failing diagnostic calls", "limit")
    assert result["iteration_count"] == 6
    assert result["next"] == "END" and result["outcome"] == "cycle_limit"
    assert len(result["executed_tool_hashes"]) == 6
    assert len(set(result["executed_tool_hashes"])) == 6

def test_repeated_call_trips_before_second_execution(graph, thread):
    result = graph.submit(thread, "Identical failing diagnostic calls", "repeat")
    assert result["iteration_count"] == 2
    assert result["next"] == "END" and result["outcome"] == "duplicate"
    assert sum(e["node"] == "tool_executor" for e in result["trace"]) == 1

def test_canonical_hash_ignores_order_of_argument_keys():
    a = {"name": "sample", "args": {"city": "Seattle", "days": 1}}
    b = {"name": "sample", "args": {"days": 1, "city": "Seattle"}}
    assert fingerprint(a) == fingerprint(b)
    assert len(fingerprint(a)) == 64
