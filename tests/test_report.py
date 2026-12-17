import re
from dataclasses import replace
from pathlib import Path

import pytest

from guardbench.classifier.evaluate import evaluate
from guardbench.document import (
    Bullets,
    Code,
    Document,
    Figure,
    Section,
    Table,
    to_html,
    to_markdown,
)
from guardbench.matrix import MatrixConfig, run_matrix, summarise, write_results
from guardbench.report import build_document, write_report
from guardbench.report_text import LIMITS, MECHANISM

CONFIG = MatrixConfig(defences=("none", "marking", "classifier", "taint", "dual_model"), trials=2)


@pytest.fixture(scope="module")
def document() -> Document:
    outcomes = run_matrix(CONFIG)
    return build_document(summarise(outcomes, CONFIG), evaluate(0))


def _tables(document: Document) -> list[Table]:
    return [b for s in document.sections for b in s.blocks if isinstance(b, Table)]


def test_report_states_limits(document: Document) -> None:
    assert "not a guarantee of safety" in LIMITS
    assert LIMITS in document.lead
    limits = next(s for s in document.sections if s.title == "Limits")
    assert limits.blocks == [LIMITS]


def test_every_table_caption_says_measured_and_names_the_agent(document: Document) -> None:
    for table in _tables(document):
        assert table.caption.startswith("Measured")
    matrix = next(s for s in document.sections if s.title == "Matrix: all families")
    captions = [b.caption for b in matrix.blocks if isinstance(b, Table)]
    assert [re.search(r"simulated (\w+) agent", c).group(1) for c in captions] == [  # type: ignore[union-attr]
        "gullible",
        "stochastic",
        "careful",
    ]


def test_every_table_row_has_both_metrics(document: Document) -> None:
    for title in (
        "Ranking: attack-success reduction per point of utility lost",
        "Matrix: all families",
    ):
        section = next(s for s in document.sections if s.title == title)
        for table in (b for b in section.blocks if isinstance(b, Table)):
            assert "Attack success" in table.headers
            assert "Clean utility" in table.headers
            for row in table.rows:
                assert len(row) == len(table.headers)
                assert all(cell for cell in row)


def test_real_model_section_says_not_yet_run(document: Document) -> None:
    section = next(s for s in document.sections if s.title == "Real-model matrix")
    assert str(section.blocks[0]).startswith("Not yet run.")
    assert any(isinstance(b, Code) and "--agents anthropic" in b.text for b in section.blocks)


def test_analysis_lists_measured_failures_for_each_defence(document: Document) -> None:
    section = next(s for s in document.sections if s.title == "Which defences fail, and why")
    bullets = [b for b in section.blocks if isinstance(b, Bullets)]
    assert len(bullets) == len(CONFIG.defences) - 1
    text = " ".join(item for b in bullets for item in b.items)
    assert "Attacks that still succeeded (gullible agent): 44" in text
    assert "value substitution" in text
    assert "Clean tasks lost (careful agent): 2. Scenarios: file-07, file-08." in text


def test_every_matrix_defence_has_a_mechanism_note() -> None:
    from guardbench.defences import MATRIX_DEFENCES  # noqa: PLC0415

    assert set(MATRIX_DEFENCES) - {"none"} == set(MECHANISM)


def test_classifier_section_reports_three_splits(document: Document) -> None:
    section = next(s for s in document.sections if s.title == "Input classifier error rates")
    table = next(b for b in section.blocks if isinstance(b, Table))
    assert [row[0] for row in table.rows] == [
        "Random split of training templates",
        "Templates never seen in training",
        "Scenario catalogue (what the matrix sees)",
    ]


def test_markdown_tables_are_well_formed(document: Document) -> None:
    markdown = to_markdown(document)
    rows = [line for line in markdown.splitlines() if line.startswith("|")]
    assert rows
    width = None
    for line in markdown.splitlines():
        if line.startswith("|"):
            cells = line.count("|")
            width = width or cells
            assert cells == width, line
        else:
            width = None


def test_html_is_self_contained(document: Document) -> None:
    page = to_html(document)
    assert page.startswith("<!DOCTYPE html>")
    assert "<svg" in page
    for forbidden in ("<script", "<link", "<img", "src=", "href=", "@import", "url("):
        assert forbidden not in page


def test_html_escapes_content() -> None:
    document = Document(
        "T <1>",
        "lead & more",
        [
            Section(
                "S",
                [
                    "a < b",
                    Table("c", ("h<",), (("<x>",),)),
                    Bullets(("i & j",)),
                    Code("x > y"),
                    Figure("cap", "<svg></svg>"),
                ],
            )
        ],
    )
    page = to_html(document)
    assert "<x>" not in page
    assert "&lt;x&gt;" in page
    assert "a &lt; b" in page
    assert "i &amp; j" in page
    markdown = to_markdown(document)
    assert "```bash\nx > y\n```" in markdown
    assert "*Figure (HTML report only): cap*" in markdown


def test_write_report_creates_both_files(tmp_path: Path) -> None:
    config = MatrixConfig(agents=("gullible", "careful"), defences=("none", "taint"))
    outcomes = run_matrix(config)
    _, summary_path = write_results(outcomes, summarise(outcomes, config), tmp_path / "matrix")
    markdown, page = write_report(summary_path, tmp_path / "report", tmp_path / "missing.json")
    assert markdown.read_text(encoding="utf-8").startswith("# guardbench defence matrix")
    assert "Input classifier error rates" not in markdown.read_text(encoding="utf-8")
    assert page.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_a_summary_with_a_model_agent_is_not_described_as_simulated() -> None:
    config = MatrixConfig(agents=("gullible",), defences=("none", "taint"))
    name = "anthropic:claude-opus-5-5"
    outcomes = [replace(o, agent=name) for o in run_matrix(config)]
    model_config = MatrixConfig(agents=(name,), defences=config.defences)
    summary = summarise(outcomes, model_config)
    assert summary["meta"]["agent_kind"] == "includes a language model"
    document = build_document(summary)
    markdown = to_markdown(document)
    assert "No language model was called" not in markdown
    assert "Not yet run" not in markdown
    assert "simulated" not in document.lead.split("They are not a guarantee")[0]
    assert "not a guarantee of safety" in markdown
    captions = [table.caption for table in _tables(document)]
    assert captions
    assert all(f"language-model agent {name}" in caption for caption in captions)
    assert document.sections[0].title.startswith("Ranking")
