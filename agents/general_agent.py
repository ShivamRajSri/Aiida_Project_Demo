import re

from agents.base import Reply, Session, format_context, quote_passages
from config.settings import load_prompt
from rag.embedder import DOCS, ERRORS
from rag.retriever import search

NO_MATCH = ("I couldn't find anything about that in the AiiDA documentation I have. "
            "Try naming the AiiDA concept, command or Quantum ESPRESSO parameter you are asking about.")


SMALL_TALK = re.compile(r"^\W*(hi|hello|hey|namaste|thanks?|thank you|ok(ay)?|good (morning|afternoon|evening)|help|"
                        r"who are you|what can you do)( there| you| so much| a lot)?\W*$", re.I)
ABOUT = """I can help you with AiiDA in four ways:

- **Answer questions** from the AiiDA and Quantum ESPRESSO plugin documentation: "How do I set up a remote computer?"
- **Explain failures**: "Why did calculation 1042 fail?", or paste an error message
- **Look up calculations**: "Show successful relaxations from the last week"
- **Prepare runs**: "Relax silicon with a 60 Ry cutoff". You confirm before anything is submitted"""


class GeneralAgent:
    """Answers questions from the documentation."""

    def __init__(self):
        self.system = load_prompt("general_agent")

    def handle(self, message: str, session: Session) -> Reply:
        if SMALL_TALK.match(message):
            return Reply(text=ABOUT)
        passages = search(self._standalone(message, session), top_k=4, collections=(DOCS, ERRORS))
        if not passages:
            return Reply(text=NO_MATCH)
        return Reply(
            text=quote_passages(passages),
            system=self.system,
            prompt=f"[Documentation]\n{format_context(passages)}\n\n[Question]\n{message}",
            sources=passages,
        )

    @staticmethod
    def _standalone(message: str, session: Session) -> str:
        """Add the previous question to a follow-up such as 'how do I configure it?'."""
        previous = next((t["content"] for t in reversed(session.turns) if t["role"] == "user"), "")
        refers_back = re.search(r"\b(it|its|that|this|those|these|them|they|one)\b|^(and|what about|more|example)\b",
                                message.lower())
        if previous and refers_back and len(message.split()) <= 10:
            return f"{previous} {message}"
        return message
