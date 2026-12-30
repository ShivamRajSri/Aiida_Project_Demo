import re

from agents.base import Reply, Session, find_pks, format_context, quote_passages
from config.settings import load_prompt
from rag.embedder import DOCS, ERRORS
from rag.retriever import Passage, search
from tools.mcp_server import call_tool


class DiagnosticAgent:
    """Explains failures from the process record, the exit-code table and known error messages."""

    def __init__(self):
        self.system = load_prompt("diagnostic_agent")

    def handle(self, message: str, session: Session) -> Reply:
        codes = [int(c) for c in re.findall(r"(?:exit (?:code|status)|finished \[)\W*(\d+)", message.lower())]
        pks = find_pks(message)
        points_back = re.search(r"\b(it|that|this|last|my) ?(calculation|calc|job|run|workflow|workchain|process)?\b"
                                r".*\b(fail|failed|crash|crashed|wrong|error|stop|stopped)\b", message.lower())
        if pks:
            return self._process(message, pks[0])
        if codes:
            return self._exit_code(message, codes[0])
        # A pasted or described error is matched on its text, not on an earlier process.
        if points_back and len(message.split()) <= 12:
            if session.last_process:
                return self._process(message, session.last_process)
            if re.search(r"\blast\b", message.lower()):
                failed = call_tool("query_processes", status="failed", sort="ctime", descending=True, limit=1)
                if failed:
                    return self._process(message, failed[0]["pk"])
        return self._symptom(message)

    def _process(self, message: str, pk: int) -> Reply:
        node = call_tool("get_process", pk=pk)
        if node is None:
            return Reply(text=f"There is no process with PK {pk} in the database. "
                              "Ask me to list the failed calculations to find the right one.")
        name = f"**{node['type']} {pk}** ({node['formula']})"
        if node["exit_status"] is None:
            return Reply(text=f"{name} has not failed. Its state is `{node['state']}`.", process_pk=pk)
        if node["exit_status"] == 0:
            return Reply(text=f"{name} did not fail. It finished with exit status 0.", process_pk=pk)

        entries = call_tool("get_exit_code_docs", code=node["exit_status"], process=node["type"])
        logs = call_tool("get_process_log", pk=pk)
        facts = f"{name} finished with exit code **{node['exit_status']}**: {node['exit_message']}"
        if logs:
            facts += f"\n\n```\n{logs}\n```"
        reply = self._explain(message, facts, entries[:1])
        reply.process_pk = pk
        return reply

    def _exit_code(self, message: str, code: int) -> Reply:
        entries = call_tool("get_exit_code_docs", code=code)
        if not entries:
            return Reply(text=f"I have no record of exit code {code} for aiida-core or the pw.x workchains, so I "
                              "won't guess. Run `verdi process report <PK>` and paste the message here.")
        facts = f"The user asks about exit code {code}."
        return self._explain(message, facts, entries[:3], show_facts=False)

    def _symptom(self, message: str) -> Reply:
        passages = search(message, top_k=4, collections=(ERRORS, DOCS))
        if not passages:
            return Reply(text="I found no matching error pattern, so I won't guess. Paste the error message or the "
                              "exit code, or give me the PK of the failed process.")
        return Reply(
            text=quote_passages(passages),
            system=self.system,
            prompt=f"[Known errors and documentation]\n{format_context(passages)}\n\n[Problem]\n{message}",
            sources=passages,
        )

    def _explain(self, message: str, facts: str, entries: list[dict], show_facts: bool = True) -> Reply:
        """The table entry is authoritative, so it is the answer; no LLM is needed to repeat it."""
        if not entries:
            return Reply(text=f"{facts}\n\nI have no documentation for this exit code. "
                              "Check `verdi process report <PK>` for the details.")
        parts = [facts] if show_facts else []
        for e in entries:
            parts.append(f"**Exit code {e['code']}, `{e['label']}`** ({e['process']})\n\n"
                         f"{e['message']}\n\n**How to fix it:** {e['fix']}")
        sources = [Passage(f"{e['process']} exit code {e['code']}", f"{e['message']}\n{e['fix']}", "", 1.0)
                   for e in entries]
        return Reply(text="\n\n".join(parts), sources=sources)
