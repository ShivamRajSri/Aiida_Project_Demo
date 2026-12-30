"""Types and text parsing shared by the agents."""
import re
from dataclasses import dataclass, field

from rag.retriever import Passage

MATERIAL_NAMES = {
    "silicon": "Si", "gallium nitride": "GaN", "gallium arsenide": "GaAs", "rutile": "TiO2",
    "titanium dioxide": "TiO2", "titania": "TiO2", "magnesium oxide": "MgO", "magnesia": "MgO", "iron": "Fe",
}
ELEMENT_SYMBOLS = set(
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr "
    "Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm "
    "Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu".split())
# Symbols that are also English words or common abbreviations; only trusted inside a longer formula.
AMBIGUOUS = {"I", "In", "As", "At", "No", "He", "Be", "S", "P", "K", "C", "H", "N", "O", "B", "F", "U", "V", "W", "Y"}
ACRONYMS = {"PBE", "SCF", "SSSP", "HPC", "CIF", "PK", "OK", "CPU", "PBS", "SOS", "NSCF", "VASP"}


@dataclass
class Session:
    """What an agent may know about the conversation."""
    turns: list[dict] = field(default_factory=list)   # {"role", "content"} in order
    last_process: int | None = None
    last_structure: int | None = None


@dataclass
class Reply:
    """What an agent produced.

    `prompt` set: the LLM writes the answer, and `text` is used if the LLM is unavailable.
    `prompt` empty: `text` is the answer, taken directly from tool results.
    """
    text: str
    system: str = ""
    prompt: str = ""
    sources: list[Passage] = field(default_factory=list)
    table: dict | None = None
    draft: dict | None = None
    process_pk: int | None = None
    structure_pk: int | None = None


def find_formulas(text: str) -> list[str]:
    """Chemical formulas in order of appearance, for example 'Si' or 'TiO2'."""
    found = []
    for match in re.finditer(r"\b(?:[A-Z][a-z]?\d*)+\b", text):
        word = match[0]
        symbols = re.findall(r"[A-Z][a-z]?", word)
        if word in ACRONYMS or not set(symbols) <= ELEMENT_SYMBOLS or word in AMBIGUOUS:
            continue
        found.append((match.start(), word))
    lowered = text.lower()
    for name, formula in MATERIAL_NAMES.items():
        match = re.search(rf"\b{name}\b", lowered)
        if match:
            found.append((match.start(), formula))
    return list(dict.fromkeys(formula for _, formula in sorted(found)))


def find_pks(text: str) -> list[int]:
    """Numbers the user clearly means as PKs: 'pk 1042', 'calculation 1042', '#1042' or 'compare 1040 and 1041'."""
    lowered = re.sub(r"exit (?:code|status)s?\W*\d+", " ", text.lower())
    # Drop numbers with a unit or a comparison: they are physical values, not PKs.
    lowered = re.sub(r"[<>]=?\s*\d+(?:\.\d+)?|(?<!pk)(?<!pk )=\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:ev|ry|days?|hours?|weeks?|months?|atoms?|k-?points?|iterations?)\b",
                     " ", lowered)
    marked = re.findall(r"(?:pk|node|calculation|calc|process|workchain|workflow|job|structure|#)\W{0,3}(\d+)\b", lowered)
    return list(dict.fromkeys(int(n) for n in marked + re.findall(r"(?<![\d.x])\b(\d{3,7})\b(?![.x]\d)", lowered)))


def format_context(passages: list[Passage]) -> str:
    return "\n\n".join(f"### {p.title}\n{p.text}" for p in passages)


def quote_passages(passages: list[Passage], limit: int = 2) -> str:
    """Readable answer made only of retrieved text, for when there is no LLM."""
    parts = []
    for p in passages[:limit]:
        text = p.text + ("\n```" if p.text.count("```") % 2 else "")   # a chunk may end inside a code block
        parts.append(f"**{p.title}**\n\n{text}")
    return "\n\n---\n\n".join(parts)
