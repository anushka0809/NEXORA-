import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.storage import Store

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture()
def store(tmp_path):
    return Store(DATA, tmp_path / "state", tmp_path / "actions_log.jsonl")


@pytest.fixture()
def client(store):
    return TestClient(create_app(store))


@pytest.fixture()
def call(client):
    def _call(tool, caller, role, **args):
        return client.post(f"/tools/{tool}", json={"caller_id": caller, "role": role, "args": args}).json()
    return _call


@pytest.fixture(scope="session")
def sample_calls():
    return json.loads((DATA / "sample_calls.json").read_text())
