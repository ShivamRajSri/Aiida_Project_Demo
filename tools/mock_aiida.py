"""In-memory stand-in for an AiiDA database, used until a real profile is connected.

States follow AiiDA: a process that ran to the end is "finished" even if it failed, and
`exit_status` says whether it succeeded (0) or not.
"""
import re
import threading
from datetime import datetime, timedelta

_START = datetime.now().replace(microsecond=0)

STRUCTURES = [
    {"pk": 1010, "formula": "Si", "atoms": 2, "description": "diamond silicon"},
    {"pk": 1011, "formula": "GaN", "atoms": 4, "description": "wurtzite gallium nitride"},
    {"pk": 1012, "formula": "TiO2", "atoms": 6, "description": "rutile titanium dioxide"},
    {"pk": 1013, "formula": "MgO", "atoms": 2, "description": "rocksalt magnesium oxide"},
    {"pk": 1014, "formula": "Fe", "atoms": 1, "description": "bcc iron"},
    {"pk": 1015, "formula": "GaAs", "atoms": 2, "description": "zincblende gallium arsenide"},
]

CODES = [
    {"label": "pw@localhost", "plugin": "quantumespresso.pw", "computer": "localhost"},
    {"label": "projwfc@localhost", "plugin": "quantumespresso.projwfc", "computer": "localhost"},
]


def _process(pk, kind, formula, state, exit_status, days, energy=None, bandgap=None, message=""):
    return {"pk": pk, "type": kind, "formula": formula, "state": state, "exit_status": exit_status,
            "exit_message": message, "energy": energy, "bandgap": bandgap,
            "ctime": _START - timedelta(days=days)}


_PROCESSES = [
    _process(1040, "PwRelaxWorkChain", "Si", "finished", 0, 12, -157.3, 1.12),
    _process(1041, "PwBandsWorkChain", "GaN", "finished", 0, 9, -312.7, 3.40),
    _process(1042, "PwCalculation", "TiO2", "finished", 410, 6,
             message="The electronic minimization cycle did not reach self-consistency."),
    _process(1043, "PwRelaxWorkChain", "MgO", "finished", 0, 5, -271.9, 4.75),
    _process(1044, "PwBandsWorkChain", "GaAs", "finished", 0, 4, -402.6, 1.43),
    _process(1045, "PwCalculation", "Fe", "finished", 531, 3,
             message="The difference between the total charge and the number of electrons exceeds the threshold."),
    _process(1046, "PwRelaxWorkChain", "Si", "finished", 0, 2, -157.4, 1.11),
    _process(1047, "PwCalculation", "GaN", "finished", 120, 1, message="The job ran out of walltime."),
    _process(1048, "PwRelaxWorkChain", "GaAs", "running", None, 0),
]

_LOGS = {
    1042: "     estimated scf accuracy    <       0.08214907 Ry\n"
          "     End of self-consistent calculation\n"
          "     convergence NOT achieved after  50 iterations: stopping",
    1045: "     Error in routine electrons (1):\n     charge is wrong: smearing is needed",
    1047: "     iteration # 23     ecut=    60.00 Ry     beta= 0.70\n"
          "slurmstepd: error: *** JOB CANCELLED DUE TO TIME LIMIT ***",
}

_lock = threading.Lock()


def list_structures() -> list[dict]:
    return [dict(s) for s in STRUCTURES]


def list_codes() -> list[dict]:
    return [dict(c) for c in CODES]


def submit_workflow(workflow: str, structure_pk: int, code: str, parameters: dict,
                    dry_run: bool = True) -> dict:
    """Validate the inputs. Only `dry_run=False` creates a process."""
    structure = next((s for s in STRUCTURES if s["pk"] == structure_pk), None)
    if structure is None:
        raise ValueError(f"No StructureData with PK {structure_pk}.")
    if code not in {c["label"] for c in CODES}:
        raise ValueError(f"No code named {code}.")
    if workflow not in {"PwBaseWorkChain", "PwRelaxWorkChain", "PwBandsWorkChain"}:
        raise ValueError(f"Unsupported workflow {workflow}.")
    ecutwfc = parameters.get("ecutwfc")
    if ecutwfc is not None and not 10 <= ecutwfc <= 300:
        raise ValueError(f"ecutwfc = {ecutwfc:g} Ry is outside the accepted range of 10-300 Ry.")
    ecutrho = parameters.get("ecutrho")
    if ecutrho is not None and ecutwfc is not None and ecutrho < 4 * ecutwfc:
        raise ValueError("ecutrho must be at least 4 times ecutwfc.")
    kpoints = parameters.get("kpoints")
    if kpoints is not None and not all(1 <= k <= 50 for k in kpoints):
        raise ValueError("Each k-point mesh value must be between 1 and 50.")
    if dry_run:
        return {"valid": True, "pk": None}
    with _lock:
        pk = max(p["pk"] for p in _PROCESSES) + 1
        node = _process(pk, workflow, structure["formula"], "created", None, 0)
        node["ctime"] = datetime.now().replace(microsecond=0)
        _PROCESSES.append(node)
    return {"valid": True, "pk": pk}


def get_process(pk: int) -> dict | None:
    return next((dict(p) for p in _PROCESSES if p["pk"] == pk), None)


def get_process_log(pk: int) -> str:
    return _LOGS.get(pk, "")


def query_processes(pks: list[int] | None = None, elements: list[str] | None = None,
                    formula: str | None = None, kind: str | None = None, status: str | None = None,
                    since_days: float | None = None, bandgap_min: float | None = None,
                    bandgap_max: float | None = None, sort: str = "pk", descending: bool = False,
                    limit: int | None = None) -> list[dict]:
    """Filter processes. `status` is one of ok, failed, finished, running, created."""
    rows = [dict(p) for p in _PROCESSES]
    if pks:
        rows = [r for r in rows if r["pk"] in pks]
    if formula:
        rows = [r for r in rows if r["formula"] == formula]
    if elements:
        rows = [r for r in rows if set(elements) <= set(re.findall(r"[A-Z][a-z]?", r["formula"]))]
    if kind:
        rows = [r for r in rows if r["type"] == kind]
    if status == "ok":
        rows = [r for r in rows if r["exit_status"] == 0]
    elif status == "failed":
        rows = [r for r in rows if r["exit_status"]]
    elif status:
        rows = [r for r in rows if r["state"] == status]
    if since_days is not None:
        cutoff = datetime.now() - timedelta(days=since_days)
        rows = [r for r in rows if r["ctime"] >= cutoff]
    if bandgap_min is not None:
        rows = [r for r in rows if r["bandgap"] is not None and r["bandgap"] > bandgap_min]
    if bandgap_max is not None:
        rows = [r for r in rows if r["bandgap"] is not None and r["bandgap"] < bandgap_max]
    if sort in {"energy", "bandgap"}:
        rows = [r for r in rows if r[sort] is not None]
    rows.sort(key=lambda r: r[sort], reverse=descending)
    return rows[:limit]
