import re
from typing import Iterator

from agents.analysis_agent import AnalysisAgent
from agents.base import Reply, Session, find_formulas, find_pks
from agents.diagnostic_agent import DiagnosticAgent
from agents.general_agent import SMALL_TALK, GeneralAgent
from agents.workflow_agent import CALCULATIONS, UNSUPPORTED, WorkflowAgent
from config.settings import load_prompt
from llm.model_client import LLMUnavailable, ModelClient

HISTORY_TURNS = 4
HISTORY_CHARS = 500

QUESTION = re.compile(
    r"^\W*(how (do|can|to|does|should|would|is|are|(many|much) .*\b(need|should|use))|what('s| is| are| does| do| happens)|explain|describe|tell me about|"
    r"why (do|does|is|are|should|use)|when (do|should|is)|which .* should|should i|can i|is it|"
    r"does|do i|difference|show me how|give me an example|write)\b", re.I)
FAILURE = re.compile(
    r"\bfail(s|ed|ing|ure)?\b|\berrors?\b|exit (code|status)|not converg|n't converg|convergence not|"
    r"\bcrash|traceback|exception\b|\bexcepted\b|\bstuck\b|went wrong|oscillat|out of memory|walltime|segfault|"
    r"charge is wrong|not positive definite", re.I)
LISTING = re.compile(r"^\W*(show|list|find|get|query|search|count|how many|compare|which|give me|display|fetch|status|check)\b", re.I)
STORED = re.compile(
    r"calculations?|workflows?|process(es)?|relaxations?|\bruns?\b|\bjobs?\b|structures?|\bcodes?\b|results?|"
    r"energ(y|ies)|band ?gaps?|\bstatus\b", re.I)
ACTION = re.compile(
    r"^\W*((can|could|would|will) you |please |now |then |also |i('d| would) like (you )?to |i (want|need) (you )?to |let'?s )*"
    r"(run|submit|launch|execute|start|set ?up|prepare|create|relax|optimi[sz]e|calculate|compute|do|perform)\b", re.I)


class Orchestrator:
    def __init__(self, llm: ModelClient | None = None):
        self.llm = llm or ModelClient()
        self.prompt = load_prompt("orchestrator")
        self.agents = {
            "WORKFLOW": WorkflowAgent(),
            "ANALYSIS": AnalysisAgent(),
            "DIAGNOSTIC": DiagnosticAgent(),
            "GENERAL": GeneralAgent(),
        }

    def route(self, message: str, session: Session) -> str:
        """Clear requests are routed by rules, which is instant. The LLM decides only the unclear ones."""
        return self.route_by_rules(message, session) or self._route_by_llm(message)

    @staticmethod
    def route_by_rules(message: str, session: Session) -> str | None:
        text = message.strip()
        pks = find_pks(text)
        question = QUESTION.search(text)
        plural = re.search(r"calculations|workflows|processes|relaxations|runs|jobs", text, re.I)

        if SMALL_TALK.match(text):
            return "GENERAL"
        if FAILURE.search(text):
            if (LISTING.search(text) and plural) or re.search(r"how many", text, re.I):
                return "ANALYSIS"
            # "How do I add an error handler?" is a documentation question, not a failure report.
            if question and not pks and re.search(r"handler|handle|raise|define|return|list|find|query", text, re.I):
                return "GENERAL"
            # "Explain how exit codes work" names no particular code, so it is about the concept.
            if question and not pks and re.search(r"exit (code|status)", text, re.I) and not re.search(r"\d|fail", text):
                return "GENERAL"
            return "DIAGNOSTIC"
        # "What is the band gap of 1041?" asks for stored data even though it is phrased as a question.
        if (pks or (session.last_process and re.search(r"\b(it|that|this|last)\b", text, re.I))) \
                and re.search(r"energy|gap|status|state|result|finish|done|compare|progress", text, re.I) \
                and not ACTION.search(text):
            return "ANALYSIS"
        if re.search(r"^\W*how many\b", text, re.I) and STORED.search(text) and not re.search(r"should|need|do i", text, re.I):
            return "ANALYSIS"
        if re.search(r"^\W*(what|which)\b.*\b(codes?|structures|calculations)\b.*\b(have|available|configured|stored|running|there)\b",
                     text, re.I):
            return "ANALYSIS"
        if re.search(r"^\W*(what|which)\b.*\b(lowest|highest|largest|smallest)\b", text, re.I) and STORED.search(text):
            return "ANALYSIS"
        if question:
            return "GENERAL"
        if ACTION.search(text) and (
                find_formulas(text) or re.search(UNSUPPORTED, text, re.I) or re.search(r"\bcalculation|\bworkflow\b", text, re.I)
                or any(re.search(p, text, re.I) for p, _, _ in CALCULATIONS)):
            return "WORKFLOW"
        if LISTING.search(text) and STORED.search(text):
            return "ANALYSIS"
        if pks and len(text.split()) <= 4:
            return "ANALYSIS"
        return None

    def _route_by_llm(self, message: str) -> str:
        try:
            answer = self.llm.chat(self.prompt, message, max_tokens=5).upper()
        except LLMUnavailable:
            return "GENERAL"
        return next((label for label in self.agents if label in answer), "GENERAL")

    def answer(self, message: str, session: Session) -> Iterator[tuple[str, object]]:
        """Yield ("agent", name), ("reply", Reply), then ("token", text) pieces, and maybe ("notice", text)."""
        label = self.route(message, session)
        yield "agent", label
        reply: Reply = self.agents[label].handle(message, session)
        yield "reply", reply
        if not reply.prompt:
            yield "token", reply.text
            return
        history = [{"role": t["role"], "content": t["content"][:HISTORY_CHARS]} for t in session.turns[-HISTORY_TURNS:]]
        produced = False
        try:
            for piece in self.llm.stream(reply.system, reply.prompt, history):
                produced = True
                yield "token", piece
        except LLMUnavailable as exc:
            if produced:
                yield "notice", f"{exc} The answer above is incomplete."
            else:
                yield "notice", f"{exc} Showing the closest documentation passages instead."
                yield "token", reply.text
