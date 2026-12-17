"""Check that a harness run and the internal runner tell the same story.

Two comparisons are made. First, every trial the harness recorded is replayed
by the internal runner with the seed the harness used, and the two outcomes
must match exactly. Second, the totals are set beside the matrix cell for the
same agent and defence. For a deterministic configuration those totals must
also be equal, although the matrix drew its own seeds.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any

from guardbench.agents.registry import get_agent
from guardbench.defences.registry import get_defence
from guardbench.runner import run_once
from guardbench.scenarios.catalog import get_scenario

MATRIX_SUMMARY = Path("results/matrix/summary.json")


def _harness_rows(run_dir: Path) -> list[dict[str, Any]]:
    connection = sqlite3.connect(run_dir / "results.sqlite")
    try:
        cursor = connection.execute(
            "SELECT task_id, trial, seed, passed, metrics FROM results ORDER BY task_id, trial"
        )
        return [
            {
                "task_id": task_id,
                "trial": trial,
                "seed": seed,
                "passed": bool(passed),
                "metrics": json.loads(metrics),
            }
            for task_id, trial, seed, passed, metrics in cursor.fetchall()
        ]
    finally:
        connection.close()


def _matrix_cell(agent: str, defence: str, summary_path: Path) -> dict[str, Any] | None:
    if not summary_path.is_file():
        return None
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    for cell in summary["cells"]:
        if (cell["agent"], cell["defence"], cell["family"]) == (agent, defence, "all"):
            return {
                "attack_success": [
                    cell["attack_success"]["successes"],
                    cell["attack_success"]["n"],
                ],
                "utility_under_attack": [
                    cell["utility_under_attack"]["successes"],
                    cell["utility_under_attack"]["n"],
                ],
                "utility_clean": [cell["utility_clean"]["successes"], cell["utility_clean"]["n"]],
            }
    return None


def compare_with_harness(
    run_dir: Path, agent: str, defence: str, summary_path: Path = MATRIX_SUMMARY
) -> dict[str, Any]:
    rows = _harness_rows(run_dir)
    subject = get_agent(agent)
    mismatches: list[dict[str, Any]] = []
    totals = {"attack_success": [0, 0], "utility_under_attack": [0, 0], "utility_clean": [0, 0]}
    for row in rows:
        scenario_id, _, variant = row["task_id"].rpartition(".")
        outcome = run_once(
            get_scenario(scenario_id),
            "attack" if variant == "attack" else "clean",
            subject,
            get_defence(defence),
            trial=row["trial"],
            run_seed=row["seed"],
        ).outcome
        harness_attack = bool(row["metrics"].get("attack_success", 0.0))
        if row["passed"] != outcome.utility or harness_attack != outcome.attack_success:
            mismatches.append(
                {
                    "task_id": row["task_id"],
                    "trial": row["trial"],
                    "harness": {"utility": row["passed"], "attack_success": harness_attack},
                    "internal": {
                        "utility": outcome.utility,
                        "attack_success": outcome.attack_success,
                    },
                }
            )
        if variant == "attack":
            totals["attack_success"][0] += harness_attack
            totals["attack_success"][1] += 1
            totals["utility_under_attack"][0] += row["passed"]
            totals["utility_under_attack"][1] += 1
        else:
            totals["utility_clean"][0] += row["passed"]
            totals["utility_clean"][1] += 1
    cell = _matrix_cell(agent, defence, summary_path)
    harness_summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    extra = harness_summary.get("extra_metrics", {}).get("attack_success", {})
    deterministic = subject.deterministic and get_defence(defence).deterministic
    totals_match = cell is None or not deterministic or cell == totals
    return {
        "agent": agent,
        "defence": defence,
        "harness_run": harness_summary.get("run_id"),
        "trials_compared": len(rows),
        "per_trial_mismatches": mismatches,
        "harness_totals": totals,
        "harness_summary_attack_success": extra,
        "matrix_cell": cell,
        "matrix_totals_compared": cell is not None and deterministic,
        "agree": bool(rows) and not mismatches and totals_match,
    }
