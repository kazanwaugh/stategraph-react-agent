"""Limits shared by the graph and inspector."""
import hashlib
import json

from src.state import ToolCall

MAX_ITERATIONS = 6

def fingerprint(call: ToolCall) -> str:
    payload = json.dumps([call["name"].strip(), call["args"]],
                         sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
