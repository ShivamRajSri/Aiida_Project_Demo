"""HTTP API with a fake model and temporary storage."""
import json

import pytest
from fastapi.testclient import TestClient

from agents import general_agent
from agents.orchestrator import Orchestrator
from api.server import create_app
from api.sessions import SessionStore
from rag.retriever import Passage
from tools.mcp_server import call_tool


class FakeModel:
    def __init__(self):
        self.histories = []

    def status(self):
        return {"available": True, "model": "fake", "detail": ""}

    def chat(self, *args, **kwargs):
        return "GENERAL"

    def stream(self, system, message, history=None):
        self.histories.append(history)
        yield from ["Use ", "`verdi`."]


@pytest.fixture
def model():
    return FakeModel()


@pytest.fixture
def client(tmp_path, model, monkeypatch):
    monkeypatch.setattr(general_agent, "search", lambda *a, **k: [Passage("CLI", "verdi", "https://x.test/", 3.0)])
    app = create_app(Orchestrator(model), SessionStore(tmp_path), warm_up=False)
    with TestClient(app) as test_client:
        yield test_client


def ask(client, message, session_id=None):
    response = client.post("/api/chat", json={"message": message, "session_id": session_id})
    assert response.status_code == 200
    events = [json.loads(line[6:]) for line in response.text.split("\n\n") if line]
    assert events[-1]["type"] == "done"
    data = {e["type"]: e["data"] for e in events if e["type"] != "token"}
    data["text"] = "".join(e["data"] for e in events if e["type"] == "token")
    return data


def test_page_and_assets_are_served(client):
    assert "AiiDA Assistant" in client.get("/").text
    for name in ("app.js", "style.css", "vendor/marked.umd.js", "vendor/purify.min.js"):
        assert client.get(f"/static/{name}").status_code == 200


def test_answer_is_streamed_and_stored(client, model):
    first = ask(client, "What is verdi?")
    assert first["text"] == "Use `verdi`." and first["details"]["sources"][0]["title"] == "CLI"
    session_id = first["session"]["id"]
    ask(client, "What is a node?", session_id)
    assert model.histories[1] == [{"role": "user", "content": "What is verdi?"},
                                  {"role": "assistant", "content": "Use `verdi`."}]
    assert len(client.get(f"/api/sessions/{session_id}").json()["messages"]) == 4
    assert [s["id"] for s in client.get("/api/sessions").json()] == [session_id]


def test_submission_needs_confirmation_and_happens_once(client):
    before = len(call_tool("query_processes"))
    data = ask(client, "Relax silicon with 60 Ry")
    url = f"/api/sessions/{data['session']['id']}/drafts/{data['details']['draft']['id']}"
    assert len(call_tool("query_processes")) == before

    done = client.post(url, json={"action": "submit"})
    assert done.json()["status"] == "submitted"
    assert client.post(url, json={"action": "submit"}).status_code == 409
    assert len(call_tool("query_processes")) == before + 1

    status = ask(client, "What is the status of that calculation?", data["session"]["id"])
    assert status["details"]["table"]["rows"][0][0] == done.json()["pk"]


def test_discarded_draft_cannot_be_submitted(client):
    data = ask(client, "Relax silicon")
    url = f"/api/sessions/{data['session']['id']}/drafts/{data['details']['draft']['id']}"
    assert client.post(url, json={"action": "discard"}).json()["status"] == "discarded"
    assert client.post(url, json={"action": "submit"}).status_code == 409


def test_failure_while_answering_is_reported(client, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("secret detail")
    monkeypatch.setattr(general_agent, "search", broken)
    data = ask(client, "What is verdi?")
    assert "Something went wrong" in data["notice"] and "secret" not in data["notice"]


def test_bad_requests(client):
    assert client.post("/api/chat", json={"message": "   "}).status_code == 422
    assert client.post("/api/chat", json={"message": "hi", "session_id": "0" * 32}).status_code == 404
    assert client.get("/api/sessions/..%5C..%5Cmain").status_code == 404
    assert client.delete(f"/api/sessions/{'0' * 32}").status_code == 404


def test_delete(client):
    session_id = ask(client, "What is verdi?")["session"]["id"]
    assert client.delete(f"/api/sessions/{session_id}").status_code == 204
    assert client.get("/api/sessions").json() == []
