"""SQLite transactions serialize graph transitions and checkpoint writes."""
from collections.abc import Callable
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from src.state import AgentState, fresh

class Conflict(Exception):
    """A decision or update no longer matches the saved thread state."""

class Checkpointer:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("CREATE TABLE IF NOT EXISTS checkpoints (id TEXT PRIMARY KEY, state TEXT NOT NULL)")

    def connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def read(self, thread_id: str) -> AgentState:
        with closing(self.connect()) as db:
            return self._read(db, thread_id)

    def update(self, thread_id: str, change: Callable[[AgentState], AgentState]) -> AgentState:
        """Commit simulation effects together with the state and consumed ticket."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            state = change(self._read(db, thread_id))
            db.execute(
                "INSERT INTO checkpoints (id,state) VALUES (?,?) "
                "ON CONFLICT(id) DO UPDATE SET state=excluded.state",
                (thread_id, json.dumps(state)),
            )
            return state

    @staticmethod
    def _read(db, thread_id: str) -> AgentState:
        row = db.execute("SELECT state FROM checkpoints WHERE id=?", (thread_id,)).fetchone()
        return json.loads(row[0]) if row else fresh(thread_id)
