"""Local web console for simulating and inspecting graph runs."""
import os
from pathlib import Path
import sqlite3
from typing import Literal
from uuid import UUID

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
import httpx
from pydantic import BaseModel, Field

from src.graph import Graph
from src.planner import offline, with_openai
from src.store import Checkpointer, Conflict

load_dotenv()

class Request(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)
    diagnostic: Literal["off", "repeat", "limit"] = "off"
    mode: Literal["offline", "openai"] = "offline"

class Decision(BaseModel):
    ticket_id: str = Field(min_length=32, max_length=32, pattern=r"^[0-9a-f]+$")
    choice: Literal["APPROVED", "REJECTED"]

def create_app(path: Path) -> FastAPI:
    store = Checkpointer(path)
    graph = Graph(store)
    application = FastAPI(title="Live Event Ops Desk")

    @application.get("/", response_class=HTMLResponse)
    def index() -> str:
        return Path(__file__).with_name("console.html").read_text(encoding="utf-8")

    @application.get("/api/threads/{thread_id}")
    def inspect(thread_id: UUID) -> dict:
        return store.read(str(thread_id))

    @application.post("/api/threads/{thread_id}/requests")
    def request(thread_id: UUID, req: Request) -> dict:
        prompt = req.prompt.strip()
        if not prompt:
            raise HTTPException(422, "Enter a request.")
        try:
            planner = offline
            if req.mode == "openai" and req.diagnostic == "off":
                key = os.getenv("OPENAI_API_KEY")
                if not key:
                    raise HTTPException(400, "Configure OPENAI_API_KEY or select Offline simulation.")
                planner = with_openai(key, os.getenv("OPENAI_MODEL") or "gpt-4o-mini")
            return graph.submit(str(thread_id), prompt, req.diagnostic, planner)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except sqlite3.OperationalError:
            raise HTTPException(503, "The checkpoint store is busy. Retry shortly.") from None
        except httpx.HTTPError:
            raise HTTPException(502, "The model request failed. Offline simulation is available.") from None
        except (ValueError, KeyError, AttributeError, TypeError, IndexError):
            raise HTTPException(422, "The request could not be turned into a valid tool plan.") from None

    @application.post("/api/threads/{thread_id}/decisions")
    def resume(thread_id: UUID, decision: Decision) -> dict:
        try:
            return graph.resume(str(thread_id), decision.ticket_id, decision.choice)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except sqlite3.OperationalError:
            raise HTTPException(503, "The checkpoint store is busy. Retry shortly.") from None

    return application

app = create_app(Path(os.getenv("CHECKPOINT_DB", "var/checkpoints.sqlite3")))
