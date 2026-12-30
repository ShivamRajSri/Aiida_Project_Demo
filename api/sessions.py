"""Conversations, stored as one JSON file each."""
import json
import re
import threading
import time
import uuid

from agents.base import Session
from config import settings


class SessionStore:
    def __init__(self, folder=None):
        self.folder = folder or settings.DATA_DIR / "sessions"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    def _path(self, session_id: str):
        # The id comes from the browser and becomes a file name, so accept only what create() makes.
        if not re.fullmatch(r"[0-9a-f]{32}", session_id):
            raise KeyError(session_id)
        return self.folder / f"{session_id}.json"

    def create(self, title: str) -> dict:
        title = " ".join(title.split())
        record = {"id": uuid.uuid4().hex, "title": title if len(title) <= 60 else title[:59] + "…",
                  "updated": time.time(), "last_process": None, "last_structure": None, "messages": []}
        self.save(record)
        return record

    def get(self, session_id: str) -> dict:
        path = self._path(session_id)
        with self.lock:
            if not path.exists():
                raise KeyError(session_id)
            return json.loads(path.read_text(encoding="utf-8"))

    def save(self, record: dict) -> None:
        record["updated"] = time.time()
        path = self._path(record["id"])
        with self.lock:
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            temporary.replace(path)

    def delete(self, session_id: str) -> None:
        with self.lock:
            self._path(session_id).unlink(missing_ok=True)

    def list(self) -> list[dict]:
        records = []
        with self.lock:
            for path in self.folder.glob("*.json"):
                try:
                    record = json.loads(path.read_text(encoding="utf-8"))
                    records.append({k: record[k] for k in ("id", "title", "updated")})
                except (ValueError, KeyError):
                    continue
        return sorted(records, key=lambda r: r["updated"], reverse=True)


def to_context(record: dict) -> Session:
    return Session(
        turns=[{"role": m["role"], "content": m["content"]} for m in record["messages"] if m["content"]],
        last_process=record["last_process"],
        last_structure=record["last_structure"],
    )
