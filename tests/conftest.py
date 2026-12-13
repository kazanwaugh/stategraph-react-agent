from uuid import uuid4

import pytest

from src.graph import Graph
from src.store import Checkpointer

@pytest.fixture
def graph(tmp_path):
    return Graph(Checkpointer(tmp_path / "state.db"))

@pytest.fixture
def thread():
    return str(uuid4())
