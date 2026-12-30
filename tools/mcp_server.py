"""Tool registry: the only path from the agents to AiiDA.

To use a real AiiDA profile, write a module with the same functions as `mock_aiida`
and change the import below.
"""
from typing import Any

from rag.embedder import load_exit_codes
from tools import mock_aiida as backend

DATA_SOURCE = "demo"


def get_exit_code_docs(code: int, process: str | None = None) -> list[dict]:
    """Look up an exit code. With `process`, prefer the entry of that class, then of plain CalcJobs."""
    matches = [e for e in load_exit_codes() if e["code"] == code]
    if process:
        parents = ["CalcJob"] if process.endswith("Calculation") else ["BaseRestartWorkChain"]
        for owner in [process, *parents, "Process"]:
            exact = [e for e in matches if e["process"] == owner]
            if exact:
                return exact
    # Without a class, pw.x itself is the most common meaning.
    return sorted(matches, key=lambda e: e["process"] != "PwCalculation")


TOOLS: dict[str, dict[str, Any]] = {
    "submit_workflow": {
        "description": "Validate workflow inputs, and submit them only when dry_run is False.",
        "fn": backend.submit_workflow,
    },
    "query_processes": {
        "description": "Filter processes by formula, type, status, age or band gap.",
        "fn": backend.query_processes,
    },
    "get_process": {
        "description": "Get one process by its PK.",
        "fn": backend.get_process,
    },
    "get_process_log": {
        "description": "Get the log excerpt of a process by its PK.",
        "fn": backend.get_process_log,
    },
    "list_structures": {
        "description": "List the stored crystal structures.",
        "fn": backend.list_structures,
    },
    "list_codes": {
        "description": "List the configured codes.",
        "fn": backend.list_codes,
    },
    "get_exit_code_docs": {
        "description": "Explain an exit code.",
        "fn": get_exit_code_docs,
    },
}


def call_tool(name: str, **kwargs: Any) -> Any:
    if name not in TOOLS:
        raise ValueError(f"Unknown tool: {name}")
    return TOOLS[name]["fn"](**kwargs)


def list_tools() -> str:
    return "\n".join(f"- {name}: {tool['description']}" for name, tool in TOOLS.items())
