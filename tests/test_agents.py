"""Routing, parsing and tool behaviour. No model or index is loaded here."""
import pytest

from agents import diagnostic_agent, general_agent
from agents.analysis_agent import AnalysisAgent
from agents.base import Session, find_formulas, find_pks
from agents.diagnostic_agent import DiagnosticAgent
from agents.general_agent import GeneralAgent
from agents.orchestrator import Orchestrator
from agents.workflow_agent import WorkflowAgent
from llm.model_client import LLMUnavailable
from rag.retriever import Passage
from tools.mcp_server import call_tool

PASSAGE = Passage("Daemon", "Run `verdi daemon start`.", "", 5.0)


@pytest.mark.parametrize("message, expected", [
    ("What is AiiDA?", "GENERAL"),
    ("hello", "GENERAL"),
    ("Thanks!", "GENERAL"),
    ("How do I submit a WorkChain to the daemon?", "GENERAL"),
    ("How do I run a relaxation for silicon?", "GENERAL"),
    ("What does ecutwfc control?", "GENERAL"),
    ("How many k-points do I need for silicon?", "GENERAL"),
    ("How do I write an error handler for a workchain?", "GENERAL"),
    ("Explain how exit codes work", "GENERAL"),
    ("Run a DFT calculation for silicon", "WORKFLOW"),
    ("Can you submit a band structure for GaN", "WORKFLOW"),
    ("Please relax TiO2 with 80 Ry", "WORKFLOW"),
    ("Set up a geometry optimization", "WORKFLOW"),
    ("now run a bandstructure on that structure", "WORKFLOW"),
    ("Show calculations with bandgap greater than 3 eV", "ANALYSIS"),
    ("What is the bandgap of calculation 1041?", "ANALYSIS"),
    ("List failed calculations from the last 7 days", "ANALYSIS"),
    ("Which calculation has the lowest energy?", "ANALYSIS"),
    ("How many calculations failed this week?", "ANALYSIS"),
    ("Which codes are configured?", "ANALYSIS"),
    ("Compare 1040 and 1046", "ANALYSIS"),
    ("Why did calculation 1042 fail?", "DIAGNOSTIC"),
    ("My SCF calculation is not converging", "DIAGNOSTIC"),
    ("What does exit code 410 mean?", "DIAGNOSTIC"),
    ("My process is stuck in created", "DIAGNOSTIC"),
])
def test_rules_route_clear_messages(message, expected):
    assert Orchestrator.route_by_rules(message, Session()) == expected


def test_follow_up_about_the_last_process_is_analysis():
    assert Orchestrator.route_by_rules("Is it finished?", Session(last_process=1040)) == "ANALYSIS"


@pytest.mark.parametrize("text, expected", [
    ("Why did calculation 1042 fail?", [1042]),
    ("compare 1040 and 1041", [1040, 1041]),
    ("exit code 410", []),
    ("bandgap > 3 eV in the last 30 days", []),
    ("ecutwfc 100 Ry", []),
    ("relax with ecutwfc = 100", []),
    ("pk=12", [12]),
])
def test_find_pks(text, expected):
    assert find_pks(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("Run SCF with PBE for silicon", ["Si"]),
    ("How is the simulation in AiiDA", []),
    ("I need TiO2 and GaN", ["TiO2", "GaN"]),
])
def test_find_formulas(text, expected):
    assert find_formulas(text) == expected


def ask_analysis(message, session=None):
    reply = AnalysisAgent().handle(message, session or Session())
    return reply, [row[0] for row in reply.table["rows"]] if reply.table else []


@pytest.mark.parametrize("message, pks", [
    ("Show calculations with a band gap above 3 eV", [1041, 1043]),
    ("band gap between 1.2 and 3.5 eV", [1041, 1044]),
    ("list failed calculations", [1042, 1045, 1047]),
    ("list failed calculations from the last 4 days", [1045, 1047]),
    ("which calculations contain Ga", [1041, 1044, 1047, 1048]),
    ("successful relaxations of silicon", [1040, 1046]),
    ("which calculation has the lowest energy", [1044]),
    ("compare 1040 and 1046", [1040, 1046]),
])
def test_analysis_filters(message, pks):
    assert [pk for pk in ask_analysis(message)[1] if pk <= 1048] == pks


def test_analysis_unknown_pk():
    reply, pks = ask_analysis("status of calculation 9999")
    assert pks == [] and "No process with PK 9999" in reply.text


def test_diagnosis_uses_the_right_exit_code():
    reply = DiagnosticAgent().handle("Why did calculation 1042 fail?", Session())
    assert "mixing_beta" in reply.text and reply.process_pk == 1042 and not reply.prompt


def test_diagnosis_of_a_process_that_did_not_fail():
    assert "did not fail" in DiagnosticAgent().handle("Why did 1040 fail?", Session()).text


def test_diagnosis_of_a_missing_process_does_not_fall_back_to_another():
    assert "no process with PK 9999" in DiagnosticAgent().handle("why did calculation 9999 fail", Session()).text


def test_diagnosis_follow_up_and_last():
    agent = DiagnosticAgent()
    assert agent.handle("why did it fail?", Session(last_process=1045)).process_pk == 1045
    assert agent.handle("why did my last calculation fail?", Session()).process_pk == 1047


def test_unknown_exit_code_is_not_guessed():
    assert "won't guess" in DiagnosticAgent().handle("what is exit code 9876", Session()).text


def test_exit_code_depends_on_the_process_class():
    label = lambda p: call_tool("get_exit_code_docs", code=401, process=p)[0]["label"]
    assert label("PwRelaxWorkChain") != label("PwBaseWorkChain")


def test_symptom_without_a_match(monkeypatch):
    monkeypatch.setattr(diagnostic_agent, "search", lambda *a, **k: [])
    assert "won't guess" in DiagnosticAgent().handle("my toaster gives an error", Session()).text


def test_workflow_only_prepares_a_draft():
    before = len(call_tool("query_processes"))
    reply = WorkflowAgent().handle("Relax silicon with 60 Ry and a 6x6x6 mesh", Session())
    inputs = reply.draft["inputs"]
    assert len(call_tool("query_processes")) == before
    assert inputs["structure_pk"] == 1010 and inputs["workflow"] == "PwRelaxWorkChain"
    assert inputs["parameters"] == {"calculation": "relax", "ecutwfc": 60.0, "kpoints": [6, 6, 6], "protocol": "balanced"}


@pytest.mark.parametrize("message, expected", [
    ("Run a relaxation", "Which structure"),
    ("Relax NaCl", "no NaCl structure"),
    ("Relax silicon with ecutwfc 5000", "outside the accepted range"),
    ("Run a phonon calculation for silicon", "can't prepare a phonon"),
    ("Run something on silicon", "What should I run"),
])
def test_workflow_asks_instead_of_guessing(message, expected):
    reply = WorkflowAgent().handle(message, Session())
    assert reply.draft is None and expected in reply.text


@pytest.mark.parametrize("text, expected", [
    ("a 60 Ry cutoff and a 6x6x6 mesh", {"ecutwfc": 60, "kpoints": [6, 6, 6]}),
    ("ecutwfc=45 ecutrho=360", {"ecutwfc": 45, "ecutrho": 360}),
    ("ecutrho 480 Ry", {"ecutrho": 480}),
    ("cutoff of 50, 4 x 4 x 2 k-points", {"ecutwfc": 50, "kpoints": [4, 4, 2]}),
    ("fast protocol", {"protocol": "fast"}),
])
def test_workflow_parameters(text, expected):
    assert WorkflowAgent._parameters(text.lower()) == {"protocol": "balanced", **expected}

def test_workflow_uses_the_previous_structure():
    reply = WorkflowAgent().handle("now run a bandstructure on that structure", Session(last_structure=1011))
    assert reply.draft["inputs"]["structure_pk"] == 1011


def test_follow_up_question_includes_the_previous_one(monkeypatch):
    queries = []
    monkeypatch.setattr(general_agent, "search", lambda q, **k: queries.append(q) or [PASSAGE])
    turns = [{"role": "user", "content": "What is the daemon?"}, {"role": "assistant", "content": "..."}]
    GeneralAgent().handle("How do I start it?", Session(turns=turns))
    assert queries == ["What is the daemon? How do I start it?"]


class DeadModel:
    def chat(self, *a, **k):
        raise LLMUnavailable("The model is down.")

    def stream(self, *a, **k):
        raise LLMUnavailable("The model is down.")
        yield


def test_passages_are_shown_when_the_model_is_down(monkeypatch):
    monkeypatch.setattr(general_agent, "search", lambda *a, **k: [PASSAGE])
    events = list(Orchestrator(DeadModel()).answer("What is the daemon?", Session()))
    assert [kind for kind, _ in events] == ["agent", "reply", "notice", "token"]
    assert "verdi daemon start" in events[-1][1]


def test_unclear_message_without_a_model_goes_to_general():
    assert Orchestrator(DeadModel()).route("hmm silicon", Session()) == "GENERAL"
