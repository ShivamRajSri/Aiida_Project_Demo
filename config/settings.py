"""Central configuration. Every value can be overridden with an environment variable."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# LLM (Ollama)
OLLAMA_HOST = os.getenv("AIIDA_OLLAMA_HOST", "http://127.0.0.1:11434")
LLM_MODEL = os.getenv("AIIDA_LLM_MODEL", "mistral")
LLM_CONTEXT = int(os.getenv("AIIDA_LLM_CONTEXT", "4096"))
LLM_TIMEOUT = float(os.getenv("AIIDA_LLM_TIMEOUT", "300"))
# Number of model layers on the GPU. Unset: Ollama decides. 0: CPU only.
LLM_NUM_GPU = os.getenv("AIIDA_LLM_NUM_GPU")

# RAG
CURATED_DIR = ROOT / "rag" / "knowLedge_base"
OFFICIAL_DIR = ROOT / "rag" / "official_docs"
EXIT_CODES_FILE = ROOT / "rag" / "exit_codes.json"
EMBED_MODEL = "all-MiniLM-L6-v2"
RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L2-v2"

# Runtime data (not committed)
DATA_DIR = Path(os.getenv("AIIDA_DATA_DIR", ROOT / "data"))


def load_prompt(name: str) -> str:
    return (ROOT / "config" / "prompts" / f"{name}.txt").read_text(encoding="utf-8")
