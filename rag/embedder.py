"""Builds and loads the persistent vector index.

Two collections:
  aiida_docs  curated notes plus the official documentation
  dft_errors  exit codes and Quantum ESPRESSO error signatures
The index is rebuilt only when a knowledge-base file changes.
"""
import hashlib
import json
import re
import threading
from pathlib import Path

import chromadb

from config import settings

INDEX_VERSION = "1"          # bump when chunking changes
MAX_CHARS = 900              # about 220 tokens; the embedding model truncates at 256
DOCS, ERRORS = "aiida_docs", "dft_errors"

_lock = threading.RLock()
_model = None
_collections: dict | None = None


def get_model():
    global _model
    with _lock:
        if _model is None:
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer(settings.EMBED_MODEL)
        return _model


def load_exit_codes() -> list[dict]:
    return json.loads(settings.EXIT_CODES_FILE.read_text(encoding="utf-8"))


def _split_sections(text: str) -> list[tuple[str, str]]:
    """Split Markdown on headings, ignoring '#' comments inside code fences."""
    sections, path, body, fenced = [], [], [], False

    def flush():
        content = "\n".join(body).strip()
        if content:
            sections.append((" › ".join(t for _, t in path), content))
        body.clear()

    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        heading = None if fenced else re.match(r"(#{1,6}) (.+)", line)
        if heading:
            flush()
            level = len(heading[1])
            path = [p for p in path if p[0] < level] + [(level, heading[2].strip())]
        else:
            body.append(line)
    flush()
    return sections


def _pack(text: str) -> list[str]:
    """Pack paragraphs into chunks of at most MAX_CHARS, repeating the last short one as overlap."""
    parts = []
    for paragraph in re.split(r"\n\s*\n", text):
        while len(paragraph) > MAX_CHARS:
            cut = max(paragraph.rfind("\n", 0, MAX_CHARS), paragraph.rfind(". ", 0, MAX_CHARS) + 1)
            cut = cut if cut > MAX_CHARS // 3 else MAX_CHARS
            parts.append(paragraph[:cut])
            paragraph = paragraph[cut:]
        if paragraph.strip():
            parts.append(paragraph.rstrip())
    chunks, current = [], []
    for part in parts:
        if current and sum(map(len, current)) + len(part) > MAX_CHARS:
            chunks.append("\n\n".join(current))
            tail = current[-1]
            current = [tail] if len(tail) < 200 and len(tail) + len(part) <= MAX_CHARS else []
        current.append(part)
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def chunk_file(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    source = re.match(r"<!-- source: (\S+) -->\n", text)
    if source:
        text = text[source.end():]
    url = source[1] if source else ""
    chunks = []
    for heading, body in _split_sections(text):
        title = heading or path.stem.replace("_", " ").capitalize()
        for piece in _pack(body):
            chunks.append({"title": title, "url": url, "text": piece})
    return chunks


def _load_chunks() -> dict[str, list[dict]]:
    chunks = {DOCS: [], ERRORS: []}
    for path in _files():
        if path.suffix == ".json":
            continue
        target = ERRORS if path.stem.endswith("errors") else DOCS
        chunks[target] += chunk_file(path)
    for e in load_exit_codes():
        chunks[ERRORS].append({
            "title": f"{e['process']} exit code {e['code']} ({e['label']})",
            "url": "",
            "text": f"Meaning: {e['message']}\nFix: {e['fix']}",
        })
    return chunks


def _files() -> list[Path]:
    files = [settings.EXIT_CODES_FILE]
    for folder in (settings.CURATED_DIR, settings.OFFICIAL_DIR):
        files += [p for p in sorted(folder.glob("*")) if p.suffix in {".md", ".txt"}]
    return files


def _fingerprint() -> str:
    digest = hashlib.sha256(f"{INDEX_VERSION}|{settings.EMBED_MODEL}|{MAX_CHARS}".encode())
    for path in _files():
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def get_collections() -> dict:
    global _collections
    with _lock:
        if _collections is None:
            _collections = _open_or_build()
        return _collections


def _open_or_build() -> dict:
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(settings.DATA_DIR / "index"))
    stamp_file = settings.DATA_DIR / "index_fingerprint.txt"
    fingerprint = _fingerprint()
    existing = {c.name for c in client.list_collections()}
    if {DOCS, ERRORS} <= existing and stamp_file.exists() and stamp_file.read_text() == fingerprint:
        return {name: client.get_collection(name, embedding_function=None) for name in (DOCS, ERRORS)}

    stamp_file.unlink(missing_ok=True)   # an interrupted build must not look complete
    model, result = get_model(), {}
    for name, chunks in _load_chunks().items():
        if name in existing:
            client.delete_collection(name)
        collection = client.create_collection(
            name, metadata={"hnsw:space": "cosine"}, embedding_function=None)
        embeddings = model.encode([f"{c['title']}\n{c['text']}" for c in chunks],
                                  batch_size=32, normalize_embeddings=True).tolist()
        for i in range(0, len(chunks), 500):
            batch = chunks[i:i + 500]
            collection.add(
                ids=[f"{name}_{i + j}" for j in range(len(batch))],
                documents=[c["text"] for c in batch],
                metadatas=[{"title": c["title"], "url": c["url"]} for c in batch],
                embeddings=embeddings[i:i + 500],
            )
        result[name] = collection
    stamp_file.write_text(fingerprint)
    return result


if __name__ == "__main__":
    for name, collection in get_collections().items():
        print(f"{name}: {collection.count()} chunks")
