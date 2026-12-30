"""Retrieval quality on the real index. The first run builds the index."""
import pytest

from rag.embedder import DOCS, ERRORS, _pack, _split_sections
from rag.retriever import search


@pytest.mark.parametrize("query, expected", [
    ("What is AiiDA?", "framework"),
    ("How do I install AiiDA?", "verdi presto"),
    ("difference between run and submit", "daemon"),
    ("How do I set up a computer?", "verdi computer"),
    ("How do I start more daemon workers?", "verdi daemon"),
    ("How do I query nodes with filters?", "querybuilder"),
    ("What does ecutwfc control?", "cutoff"),
    ("How does caching work?", "cach"),
    ("How do I export my data to share it?", "archive"),
    ("How do I load a CIF file?", "cif"),
    ("What is the difference between a calcfunction and a workfunction?", "calcfunction"),
    ("Which protocols can I choose for a relaxation?", "protocol"),
])
def test_documentation_questions(query, expected):
    passages = search(query, top_k=4, collections=(DOCS, ERRORS))
    assert any(expected in f"{p.title} {p.text}".lower() for p in passages), [p.title for p in passages]


@pytest.mark.parametrize("query, expected", [
    ("Error in routine cdiaghg: S matrix not positive definite", "diagonalization"),
    ("my scf is oscillating and does not converge", "mixing_beta"),
    ("charge is wrong", "smearing"),
    ("my process is stuck in created", "daemon"),
    ("job killed by the scheduler, out of memory", "memory"),
    ("not enough space allocated for radial FFT", "cell_factor"),
])
def test_error_messages(query, expected):
    passages = search(query, top_k=3, collections=(ERRORS, DOCS))
    assert any(expected in p.text.lower() for p in passages), [p.title for p in passages]


@pytest.mark.parametrize("query", [
    "best pizza recipe with mozzarella", "who won the football world cup", "what is the weather in Paris"])
def test_unrelated_questions_find_nothing(query):
    assert search(query, collections=(DOCS, ERRORS)) == []


def test_headings_inside_code_are_not_split():
    sections = _split_sections("# A\n```\n# comment\n```\n## B\ntext")
    assert [title for title, _ in sections] == ["A", "A › B"]


def test_chunks_respect_the_limit():
    chunks = _pack("\n\n".join(["word " * 60] * 10 + ["x" * 3000]))
    assert max(map(len, chunks)) <= 902 and "".join(chunks).count("x") == 3000
