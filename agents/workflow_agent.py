import re
import uuid

from agents.base import Reply, Session, find_formulas
from tools.mcp_server import call_tool

DEFAULT_CODE = "pw@localhost"
# (pattern, workflow, calculation); the first match wins.
CALCULATIONS = [
    (r"band ?structures?|\bbands\b|band ?gap", "PwBandsWorkChain", "bands"),
    (r"vc-?relax|variable.cell|cell relax|full relax", "PwRelaxWorkChain", "vc-relax"),
    (r"relax|geometry|optimi[sz]", "PwRelaxWorkChain", "relax"),
    (r"\bscf\b|self.consistent|total energy|ground.state|\bdft\b|single.point", "PwBaseWorkChain", "scf"),
]
UNSUPPORTED = r"phonon|\bpdos\b|\bdos\b|density of states|molecular dynamics|\bneb\b|\bvasp\b|\bcp2k\b|hubbard"


class WorkflowAgent:
    """Prepares a submission. Nothing is submitted until the user confirms the draft."""

    def handle(self, message: str, session: Session) -> Reply:
        lowered = message.lower()
        unsupported = re.search(UNSUPPORTED, lowered)
        if unsupported:
            return Reply(text=f"I can't prepare a {unsupported[0]} run yet; I can prepare SCF, relax, vc-relax and band "
                              f"structure runs with Quantum ESPRESSO. Ask \"how do I run {unsupported[0]} in AiiDA?\" "
                              "and I'll look it up in the documentation.")

        structures = call_tool("list_structures")
        structure, problem = self._pick_structure(message, session, structures)
        if problem:
            return Reply(text=problem)
        chosen = next(((w, c) for pattern, w, c in CALCULATIONS if re.search(pattern, lowered)), None)
        if chosen is None:
            return Reply(text=f"What should I run on {structure['formula']}: SCF, relax, vc-relax or a band structure?",
                         structure_pk=structure["pk"])

        workflow, calculation = chosen
        parameters = {"calculation": calculation, **self._parameters(lowered)}
        inputs = {"workflow": workflow, "structure_pk": structure["pk"], "code": DEFAULT_CODE, "parameters": parameters}
        try:
            call_tool("submit_workflow", **inputs, dry_run=True)
        except ValueError as exc:
            return Reply(text=f"These inputs are not valid: {exc}", structure_pk=structure["pk"])

        shown = [["Workflow", workflow], ["Structure", f"{structure['formula']} (PK {structure['pk']})"],
                 ["Code", DEFAULT_CODE], ["Calculation", calculation]]
        shown.append(["ecutwfc", f"{parameters['ecutwfc']:g} Ry" if "ecutwfc" in parameters else "protocol default"])
        if "ecutrho" in parameters:
            shown.append(["ecutrho", f"{parameters['ecutrho']:g} Ry"])
        shown.append(["k-points", " × ".join(map(str, parameters["kpoints"])) if "kpoints" in parameters
                      else "protocol default"])
        shown.append(["Protocol", parameters["protocol"]])
        return Reply(
            text=f"I prepared a {calculation} run for {structure['formula']}. The inputs passed validation. "
                 "Nothing has been submitted yet: check them, then confirm.",
            draft={"id": uuid.uuid4().hex, "status": "pending", "inputs": inputs, "summary": shown},
            structure_pk=structure["pk"],
        )

    @staticmethod
    def _pick_structure(message: str, session: Session, structures: list[dict]) -> tuple[dict | None, str]:
        available = ", ".join(f"{s['formula']} (PK {s['pk']})" for s in structures)
        by_pk = re.search(r"structure\W{0,3}(?:pk\W{0,3})?(\d+)", message.lower())
        if by_pk:
            match = next((s for s in structures if s["pk"] == int(by_pk[1])), None)
            return match, "" if match else f"There is no structure with PK {by_pk[1]}. Available: {available}."
        formulas = find_formulas(message)
        if formulas:
            match = next((s for s in structures if s["formula"] == formulas[0]), None)
            return match, "" if match else f"There is no {formulas[0]} structure in the database. Available: {available}."
        if session.last_structure and re.search(r"\b(it|that|this|same|the)\b", message.lower()):
            match = next((s for s in structures if s["pk"] == session.last_structure), None)
            if match:
                return match, ""
        return None, f"Which structure should I use? Available: {available}."

    @staticmethod
    def _parameters(text: str) -> dict:
        found = {}
        named = r"\s*(?:of|to|at|is|=|:)?\s*(\d+(?:\.\d+)?)(?!\d*\s*[x×*])"
        density = re.search(r"ecutrho" + named, text)
        if density:
            found["ecutrho"] = float(density[1])
            text = text.replace(density[0], " ")
        cutoff = re.search(r"(?:ecutwfc|cut-?off)" + named, text) or re.search(r"(\d+(?:\.\d+)?)\s*ry\b", text)
        if cutoff:
            found["ecutwfc"] = float(cutoff[1])
        mesh = re.search(r"\b(\d+)\s*[x×*]\s*(\d+)\s*[x×*]\s*(\d+)\b", text)
        if mesh:
            found["kpoints"] = [int(k) for k in mesh.groups()]
        protocol = re.search(r"\b(fast|balanced|stringent)\b", text)
        found["protocol"] = protocol[1] if protocol else "balanced"
        return found
