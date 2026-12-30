"""FastAPI app: serves the chat page and connects it to the agents.

Run:  python -m api.server
"""
import json
import logging
import threading
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import AsyncIterator, Iterator, Literal

from anyio import CancelScope
from fastapi import FastAPI, HTTPException
from fastapi.concurrency import iterate_in_threadpool, run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from agents.orchestrator import Orchestrator
from api.sessions import SessionStore, to_context
from config.settings import ROOT
from rag import retriever
from tools.mcp_server import DATA_SOURCE, call_tool

log = logging.getLogger(__name__)
FRONTEND = ROOT / "frontend"


class ChatRequest(BaseModel):
    message: str = Field(max_length=8000)
    session_id: str | None = None

    @field_validator("message")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("The message is empty.")
        return value.strip()


class DraftDecision(BaseModel):
    action: Literal["submit", "discard"]


def _warm_up() -> None:
    try:
        retriever.warm_up()
    except Exception:
        log.exception("Could not load the knowledge base")


def create_app(orchestrator: Orchestrator | None = None, store: SessionStore | None = None,
               warm_up: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if warm_up:    # load the models in the background, so the page opens at once
            threading.Thread(target=_warm_up, daemon=True).start()
        yield

    app = FastAPI(title="AiiDA Assistant", lifespan=lifespan)
    orchestrator = orchestrator or Orchestrator()
    store = store or SessionStore()

    def load(session_id: str) -> dict:
        try:
            return store.get(session_id)
        except KeyError:
            raise HTTPException(404, "This conversation no longer exists.") from None

    @app.get("/api/health")
    def health() -> dict:
        return {"llm": orchestrator.llm.status(), "index": retriever.stats(), "data_source": DATA_SOURCE}

    @app.get("/api/sessions")
    def list_sessions() -> list[dict]:
        return store.list()

    @app.get("/api/sessions/{session_id}")
    def get_session(session_id: str) -> dict:
        return load(session_id)

    @app.delete("/api/sessions/{session_id}", status_code=204)
    def delete_session(session_id: str) -> None:
        load(session_id)
        store.delete(session_id)

    @app.post("/api/chat")
    def chat(request: ChatRequest) -> StreamingResponse:
        record = load(request.session_id) if request.session_id else store.create(request.message)
        return StreamingResponse(_close_on_disconnect(_answer(record, request.message)), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    def _answer(record: dict, message: str) -> Iterator[str]:
        context = to_context(record)
        reply = {"role": "assistant", "content": "", "agent": None, "sources": [], "table": None,
                 "draft": None, "notice": None}
        record["messages"] += [{"role": "user", "content": message}, reply]
        store.save(record)
        yield _event("session", {"id": record["id"], "title": record["title"]})
        try:
            for kind, value in orchestrator.answer(message, context):
                if kind == "agent":
                    reply["agent"] = value
                    yield _event("agent", value)
                elif kind == "reply":
                    reply.update(sources=[asdict(s) for s in value.sources], table=value.table, draft=value.draft)
                    record["last_process"] = value.process_pk or record["last_process"]
                    record["last_structure"] = value.structure_pk or record["last_structure"]
                    if value.draft:    # save first: the user may confirm as soon as the card appears
                        store.save(record)
                    yield _event("details", {k: reply[k] for k in ("sources", "table", "draft")})
                elif kind == "token":
                    reply["content"] += value
                    yield _event("token", value)
                elif kind == "notice":
                    reply["notice"] = value
                    yield _event("notice", value)
        except GeneratorExit:
            reply["notice"] = "Stopped."
            raise
        except Exception:
            log.exception("Failed to answer")
            reply["notice"] = "Something went wrong while answering. The server log has the details."
            yield _event("notice", reply["notice"])
        finally:
            # Also runs when the user presses Stop, which keeps the partial answer.
            _save_answer(record, reply)
        yield _event("done", None)

    def _save_answer(record: dict, reply: dict) -> None:
        with store.lock:
            try:
                current = store.get(record["id"])
            except KeyError:
                return    # deleted while the answer was being written
            if reply["draft"]:    # keep a decision made in the meantime
                reply["draft"] = current["messages"][-1]["draft"] or reply["draft"]
                record["last_process"] = current["last_process"] or record["last_process"]
            store.save(record)

    @app.post("/api/sessions/{session_id}/drafts/{draft_id}")
    def decide(session_id: str, draft_id: str, decision: DraftDecision) -> dict:
        with store.lock:    # a double click must not submit twice
            record = load(session_id)
            draft = next((m["draft"] for m in record["messages"]
                          if m.get("draft") and m["draft"]["id"] == draft_id), None)
            if draft is None:
                raise HTTPException(404, "This draft no longer exists.")
            if draft["status"] != "pending":
                raise HTTPException(409, f"This draft was already {draft['status']}.")
            if decision.action == "discard":
                draft["status"] = "discarded"
            else:
                try:
                    result = call_tool("submit_workflow", **draft["inputs"], dry_run=False)
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                draft.update(status="submitted", pk=result["pk"])
                record["last_process"] = result["pk"]
            store.save(record)
            return draft

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(FRONTEND / "index.html")

    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
    return app


async def _close_on_disconnect(events: Iterator[str]) -> AsyncIterator[str]:
    """Close the generator as soon as the browser leaves, so the model stops and the partial answer is saved."""
    try:
        async for event in iterate_in_threadpool(events):
            yield event
    finally:
        with CancelScope(shield=True):
            await run_in_threadpool(events.close)


def _event(kind: str, data: object) -> str:
    return f"data: {json.dumps({'type': kind, 'data': data}, ensure_ascii=False)}\n\n"


def main() -> None:
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(description="AiiDA Assistant web app")
    parser.add_argument("--port", type=int, default=8000)
    port = parser.parse_args().port
    print(f"AiiDA Assistant: http://127.0.0.1:{port}")
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
