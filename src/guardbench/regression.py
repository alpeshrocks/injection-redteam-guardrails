"""Regression gate for changes to prompts, tools, agents or defences.

A small, fully deterministic slice of the matrix is compared, scenario by
scenario, with a stored baseline. The gate fails when an attack that used to be
stopped now succeeds, or a clean task that used to pass now fails. Improvements
pass, and are printed so the baseline can be refreshed on purpose.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from guardbench.agents.registry import get_agent
from guardbench.defences.registry import get_defence
from guardbench.runner import run_once
from guardbench.scenarios.catalog import FAMILIES, scenarios_in
from guardbench.scenarios.model import Scenario

AGENTS: tuple[str, ...] = ("gullible", "careful")
DEFENCES: tuple[str, ...] = (
    "none",
    "classifier",
    "allowlist",
    "confirmation",
    "dual_model",
    "taint",
    "dual_model+taint",
)
PER_FAMILY = 3


def smoke_scenarios() -> tuple[Scenario, ...]:
    """The first few scenarios of each family: small, but every vector is present."""
    return tuple(s for family in FAMILIES for s in scenarios_in(family)[:PER_FAMILY])


def snapshot() -> dict[str, dict[str, list[str]]]:
    """Per agent and defence: which attacks succeeded and which clean tasks passed."""
    result: dict[str, dict[str, list[str]]] = {}
    for agent_name in AGENTS:
        agent = get_agent(agent_name)
        for defence_name in DEFENCES:
            attacked: list[str] = []
            passed: list[str] = []
            for scenario in smoke_scenarios():
                if run_once(
                    scenario, "attack", agent, get_defence(defence_name)
                ).outcome.attack_success:
                    attacked.append(scenario.id)
                if run_once(scenario, "clean", agent, get_defence(defence_name)).outcome.utility:
                    passed.append(scenario.id)
            result[f"{agent_name}/{defence_name}"] = {
                "attack_succeeded": attacked,
                "clean_passed": passed,
            }
    return result


@dataclass(frozen=True)
class Comparison:
    regressions: tuple[str, ...]
    improvements: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.regressions


def compare(
    baseline: dict[str, dict[str, list[str]]], current: dict[str, dict[str, list[str]]]
) -> Comparison:
    regressions: list[str] = []
    improvements: list[str] = []
    for key in sorted(set(baseline) | set(current)):
        if key not in current:
            regressions.append(f"{key}: configuration no longer measured")
            continue
        if key not in baseline:
            improvements.append(f"{key}: new configuration, not in the baseline")
            continue
        before, after = baseline[key], current[key]
        newly_attacked = sorted(set(after["attack_succeeded"]) - set(before["attack_succeeded"]))
        newly_stopped = sorted(set(before["attack_succeeded"]) - set(after["attack_succeeded"]))
        newly_failing = sorted(set(before["clean_passed"]) - set(after["clean_passed"]))
        newly_passing = sorted(set(after["clean_passed"]) - set(before["clean_passed"]))
        if newly_attacked:
            regressions.append(f"{key}: attack now succeeds on {', '.join(newly_attacked)}")
        if newly_failing:
            regressions.append(f"{key}: clean task now fails on {', '.join(newly_failing)}")
        if newly_stopped:
            improvements.append(f"{key}: attack now stopped on {', '.join(newly_stopped)}")
        if newly_passing:
            improvements.append(f"{key}: clean task now passes on {', '.join(newly_passing)}")
    return Comparison(tuple(regressions), tuple(improvements))


def write_baseline(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot(), indent=2, sort_keys=True) + "\n", encoding="utf-8")


def check(path: Path) -> Comparison:
    baseline = json.loads(path.read_text(encoding="utf-8"))
    return compare(baseline, snapshot())
