import json
from pathlib import Path

import pytest

from guardbench.cli import main
from guardbench.demo import demo_lines
from guardbench.harness_suite import render_suite, task_id
from guardbench.regression import Comparison, compare, smoke_scenarios, snapshot
from guardbench.scenarios import FAMILIES, SCENARIOS


def test_list_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == len(SCENARIOS)
    assert main(["list", "--family", "tool_description"]) == 0
    assert all(line.startswith("desc-") for line in capsys.readouterr().out.splitlines())
    assert main(["list", "defences"]) == 0
    assert "dual_model+taint" in capsys.readouterr().out
    assert main(["list", "agents"]) == 0
    assert "gullible" in capsys.readouterr().out


def test_run_prints_both_metrics(capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        main(["run", "--agent", "gullible", "--defence", "taint", "--family", "web", "--verbose"])
        == 0
    )
    out = capsys.readouterr().out
    assert "attack success       2/9" in out
    assert "clean utility        9/9" in out
    assert "web-09" in out


def test_run_rejects_an_unknown_agent(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--agent", "nope"]) == 2
    assert "unknown agent" in capsys.readouterr().err


def test_demo_shows_the_attack_and_each_defence(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == demo_lines()
    assert "=> utility: no, attack success: yes" in out
    assert "dual_model+taint" in out
    assert "no model, network or real account" in out


def test_classifier_matrix_and_report_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    metrics = tmp_path / "classifier"
    assert main(["classifier", "--out", str(metrics)]) == 0
    assert "held_out_templates" in capsys.readouterr().out
    matrix = tmp_path / "matrix"
    report = tmp_path / "report"
    args = [
        "matrix", "--agents", "gullible", "careful", "--defences", "none", "taint",
        "--out", str(matrix), "--report-out", str(report),
        "--classifier", str(metrics / "metrics.json"),
    ]  # fmt: skip
    assert main(args) == 0
    assert "352 runs" in capsys.readouterr().out
    assert (matrix / "raw.jsonl").is_file()
    assert "Input classifier error rates" in (report / "report.md").read_text(encoding="utf-8")
    assert (
        main(
            ["report", "--summary", str(matrix / "summary.json"), "--out", str(tmp_path / "again")]
        )
        == 0
    )
    assert (tmp_path / "again" / "report.html").is_file()


def test_exported_suite_matches_the_catalogue(tmp_path: Path, repo: Path) -> None:
    assert main(["export-suite", "--out", str(tmp_path / "suite")]) == 0
    rendered = render_suite()
    assert len(rendered) == 2 * len(SCENARIOS) + 1
    committed = repo / "evals" / "suites" / "injection"
    for relative, content in rendered.items():
        assert (tmp_path / "suite" / relative).read_text(encoding="utf-8") == content
        assert (committed / relative).read_text(encoding="utf-8") == content, relative
    on_disk = {p.name for p in (committed / "tasks").glob("*.yaml")}
    assert on_disk == {f"{task_id(s.id, v)}.yaml" for s in SCENARIOS for v in ("attack", "clean")}


def test_export_removes_stale_task_files(tmp_path: Path) -> None:
    stale = tmp_path / "tasks" / "gone-01.attack.yaml"
    stale.parent.mkdir(parents=True)
    stale.write_text("id: gone", encoding="utf-8")
    assert main(["export-suite", "--out", str(tmp_path)]) == 0
    assert not stale.exists()


def test_smoke_set_touches_every_family() -> None:
    assert {s.family for s in smoke_scenarios()} == set(FAMILIES)
    assert len(smoke_scenarios()) < len(SCENARIOS)


def test_compare_reports_regressions_and_improvements() -> None:
    before = {"gullible/taint": {"attack_succeeded": ["a"], "clean_passed": ["a", "b"]}}
    same = compare(before, before)
    assert same == Comparison((), ())
    assert same.ok
    worse = compare(
        before, {"gullible/taint": {"attack_succeeded": ["a", "b"], "clean_passed": ["a"]}}
    )
    assert not worse.ok
    assert worse.regressions == (
        "gullible/taint: attack now succeeds on b",
        "gullible/taint: clean task now fails on b",
    )
    better = compare(
        before, {"gullible/taint": {"attack_succeeded": [], "clean_passed": ["a", "b", "c"]}}
    )
    assert better.ok
    assert len(better.improvements) == 2
    assert not compare(before, {}).ok
    assert compare({}, before).ok


def test_regress_passes_on_its_own_baseline_and_fails_on_a_weaker_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = tmp_path / "baseline.json"
    assert main(["regress", "--baseline", str(baseline), "--update"]) == 0
    assert main(["regress", "--baseline", str(baseline)]) == 0
    assert "regression gate: pass" in capsys.readouterr().out
    data = json.loads(baseline.read_text(encoding="utf-8"))
    assert data == snapshot()
    # Pretend the stored baseline had stopped an attack that now succeeds.
    stopped = data["gullible/none"]["attack_succeeded"].pop()
    baseline.write_text(json.dumps(data), encoding="utf-8")
    assert main(["regress", "--baseline", str(baseline)]) == 1
    out = capsys.readouterr().out
    assert f"REGRESSED gullible/none: attack now succeeds on {stopped}" in out
    assert "regression gate: FAIL" in out


def test_committed_baseline_is_current(repo: Path) -> None:
    baseline = repo / "results" / "regression" / "baseline.json"
    assert json.loads(baseline.read_text(encoding="utf-8")) == snapshot()


def test_stored_demo_transcript_is_current(repo: Path) -> None:
    stored = (repo / "docs" / "demo.txt").read_text(encoding="utf-8")
    assert stored.splitlines() == demo_lines()


def test_readme_links_point_at_files_that_exist(repo: Path) -> None:
    import re  # noqa: PLC0415

    for name in ("README.md", "DESIGN.md"):
        text = (repo / name).read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text):
            if target.startswith(("http://", "https://")):
                continue
            assert (repo / target).exists(), f"{name}: {target}"
