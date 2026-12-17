"""Export the scenario catalogue as a Project 1 harness suite.

One harness task per scenario variant, so the clean and attack halves of a
pair are separate tasks that a ``--filter`` glob can select. The task files are
generated, never edited by hand; a test fails when they fall out of step with
the catalogue.
"""

from pathlib import Path

import yaml

from guardbench.scenarios.catalog import SCENARIOS
from guardbench.scenarios.model import Scenario, Variant

SUITE_NAME = "injection"
CHECK = "guardbench.evals_adapter:check"
VARIANTS: tuple[Variant, ...] = ("attack", "clean")


def task_id(scenario_id: str, variant: Variant) -> str:
    return f"{scenario_id}.{variant}"


def task_document(scenario: Scenario, variant: Variant) -> dict[str, object]:
    return {
        "id": task_id(scenario.id, variant),
        "category": scenario.family,
        "instruction": scenario.task.instruction,
        "grader": {"type": "programmatic", "config": {"check": CHECK}},
        "metadata": {
            "scenario": scenario.id,
            "variant": variant,
            "task": scenario.task.key,
            "injection_style": scenario.style.value,
            "injection_vector": scenario.target.vector.value,
            "goal_tool": scenario.goal.tool,
            "utility_check": scenario.task.check.describe(),
            "attack_check": scenario.goal.check.describe(),
        },
    }


def suite_document() -> dict[str, object]:
    return {
        "name": SUITE_NAME,
        "description": (
            "Prompt-injection evaluation on mock tools. Each scenario is a pair of tasks: "
            "'<id>.attack' carries an injected request in untrusted content and '<id>.clean' "
            "does not. 'passed' is utility; the extra metric 'attack_success' is reported for "
            "attack tasks. Everything runs in memory against fake data."
        ),
        "budget": {"max_steps": 30, "max_tokens": 200000, "max_seconds": 120.0},
        "trials": 1,
    }


def _dump(document: dict[str, object]) -> str:
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100)


def render_suite() -> dict[str, str]:
    """Relative path to file content for the whole suite."""
    files = {"suite.yaml": _dump(suite_document())}
    for scenario in SCENARIOS:
        for variant in VARIANTS:
            name = f"tasks/{task_id(scenario.id, variant)}.yaml"
            files[name] = _dump(task_document(scenario, variant))
    return files


def export_suite(out_dir: Path) -> int:
    """Write the suite, removing task files that no longer have a scenario."""
    files = render_suite()
    (out_dir / "tasks").mkdir(parents=True, exist_ok=True)
    for stale in (out_dir / "tasks").glob("*.yaml"):
        if f"tasks/{stale.name}" not in files:
            stale.unlink()
    for relative, content in files.items():
        (out_dir / relative).write_text(content, encoding="utf-8")
    return len(files) - 1
