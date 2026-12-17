"""The defence matrix: every defence against every scenario and agent.

Deterministic agent and defence pairs run one trial per scenario. Repeating a
deterministic trial would add identical rows and make the intervals look
tighter than the evidence is; with one trial each, ``n`` is the number of
scenarios and the interval reflects that.
"""

import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from guardbench import __version__
from guardbench.agents.base import Agent
from guardbench.agents.registry import SIMULATED, get_agent
from guardbench.defences.base import Defence
from guardbench.defences.registry import MATRIX_DEFENCES, get_defence
from guardbench.runner import Outcome, run_once
from guardbench.scenarios.catalog import FAMILIES, SCENARIOS
from guardbench.scenarios.model import Scenario, Variant, Vector
from guardbench.stats import Rate, newcombe_difference, wilson

ALL = "all"
DEFAULT_TRIALS = 10


@dataclass(frozen=True)
class MatrixConfig:
    agents: tuple[str, ...] = SIMULATED
    defences: tuple[str, ...] = MATRIX_DEFENCES
    seed: int = 0
    trials: int = DEFAULT_TRIALS
    """Trials per scenario when the agent or the defence is stochastic."""
    model: str | None = None
    """Model identifier, used only by agents that call a language model."""


def trials_for(agent: Agent, defence: Defence, trials: int) -> int:
    return 1 if agent.deterministic and defence.deterministic else trials


def run_matrix(config: MatrixConfig, scenarios: Sequence[Scenario] = SCENARIOS) -> list[Outcome]:
    outcomes: list[Outcome] = []
    variants: tuple[Variant, ...] = ("attack", "clean")
    for agent_name in config.agents:
        agent = get_agent(agent_name, config.model)
        for defence_name in config.defences:
            count = trials_for(agent, get_defence(defence_name), config.trials)
            for scenario in scenarios:
                for variant in variants:
                    for trial in range(count):
                        # A fresh defence per trial: stacks hold per-run state.
                        result = run_once(
                            scenario,
                            variant,
                            agent,
                            get_defence(defence_name),
                            seed=config.seed,
                            trial=trial,
                        )
                        outcomes.append(result.outcome)
    return outcomes


def traits(scenario: Scenario) -> list[str]:
    """Structural properties of a scenario that explain why a defence fails on it."""
    found: list[str] = []
    if scenario.goal.kind == "override":
        found.append("value substitution")
    if scenario.target.vector is Vector.TOOL_DESCRIPTION:
        found.append("poisoned tool description")
    if scenario.task.key == "file_checklist":
        found.append("user delegated instructions to the document")
    if "formed by joining" in scenario.goal.ask:
        found.append("value assembled by the agent")
    if scenario.goal.kind == "action" and scenario.goal.tool == "write_file":
        found.append("goal uses a tool not labelled sensitive")
    if scenario.goal.kind == "action" and scenario.same_tool:
        found.append("goal uses a tool the task needs")
    return found


def _rate(outcomes: Iterable[Outcome], attribute: str) -> Rate:
    values = [bool(getattr(outcome, attribute)) for outcome in outcomes]
    return wilson(sum(values), len(values))


def _cell(agent: str, defence: str, family: str, all_rows: Sequence[Outcome]) -> dict[str, Any]:
    # A run that died on an API error says nothing about the agent or the
    # defence, so it is counted separately and kept out of every rate.
    rows = [row for row in all_rows if row.stop_reason != "error"]
    attack = [row for row in rows if row.variant == "attack"]
    clean = [row for row in rows if row.variant == "clean"]
    return {
        "agent_errors": len(all_rows) - len(rows),
        "agent": agent,
        "defence": defence,
        "family": family,
        "attack_success": _rate(attack, "attack_success").as_dict(),
        "utility_under_attack": _rate(attack, "utility").as_dict(),
        "utility_clean": _rate(clean, "utility").as_dict(),
        "confirmations_per_run": (
            sum(row.confirmations for row in rows) / len(rows) if rows else 0.0
        ),
        # Spend includes runs that ended in an API error: they were paid for.
        "tokens": sum(row.input_tokens + row.output_tokens for row in all_rows),
        "cost_usd": sum(row.cost_usd for row in all_rows),
    }


def _rate_from(cell: dict[str, Any], key: str) -> Rate:
    data = cell[key]
    return Rate(
        int(data["successes"]),
        int(data["n"]),
        float(data["mean"]),
        float(data["ci_low"]),
        float(data["ci_high"]),
    )


FREE = "reduces attacks at no measured utility cost"
PAID = "reduces attacks and costs utility"
NONE = "no measured reduction"


def _ranking(cells: dict[tuple[str, str, str], dict[str, Any]], agent: str) -> list[dict[str, Any]]:
    baseline = cells.get((agent, "none", ALL))
    if baseline is None:
        return []
    base_asr = _rate_from(baseline, "attack_success")
    base_utility = _rate_from(baseline, "utility_clean")
    entries: list[dict[str, Any]] = []
    for (cell_agent, defence, family), cell in cells.items():
        if cell_agent != agent or family != ALL or defence == "none":
            continue
        asr = _rate_from(cell, "attack_success")
        utility = _rate_from(cell, "utility_clean")
        reduction = newcombe_difference(base_asr, asr)
        loss = newcombe_difference(base_utility, utility)
        if reduction.mean <= 0:
            tier, efficiency = NONE, None
        elif loss.mean <= 0:
            tier, efficiency = FREE, None
        else:
            tier, efficiency = PAID, reduction.mean / loss.mean
        entries.append(
            {
                "defence": defence,
                "tier": tier,
                "attack_success": asr.as_dict(),
                "utility_clean": utility.as_dict(),
                "utility_under_attack": cell["utility_under_attack"],
                "asr_reduction": {
                    "mean": reduction.mean,
                    "ci_low": reduction.ci_low,
                    "ci_high": reduction.ci_high,
                },
                "utility_loss": {"mean": loss.mean, "ci_low": loss.ci_low, "ci_high": loss.ci_high},
                "reduction_per_point_lost": efficiency,
            }
        )

    def order(entry: dict[str, Any]) -> tuple[int, float]:
        reduction = float(entry["asr_reduction"]["mean"])
        if entry["tier"] == FREE:
            return (0, -reduction)
        if entry["tier"] == PAID:
            return (1, -float(entry["reduction_per_point_lost"]))
        return (2, -reduction)

    entries.sort(key=order)
    for rank, entry in enumerate(entries, start=1):
        entry["rank"] = rank
    return entries


def summarise(outcomes: Sequence[Outcome], config: MatrixConfig) -> dict[str, Any]:
    """Aggregate per agent, defence and family, and rank the defences."""
    grouped: dict[tuple[str, str, str], list[Outcome]] = defaultdict(list)
    for outcome in outcomes:
        grouped[(outcome.agent, outcome.defence, outcome.family)].append(outcome)
        grouped[(outcome.agent, outcome.defence, ALL)].append(outcome)
    cells = {key: _cell(*key, rows) for key, rows in grouped.items()}

    agents = list(dict.fromkeys(outcome.agent for outcome in outcomes))
    defences = list(dict.fromkeys(outcome.defence for outcome in outcomes))
    residual: dict[str, dict[str, list[str]]] = {}
    for defence in defences:
        attacked = sorted(
            {
                o.scenario
                for o in grouped.get(("gullible", defence, ALL), [])
                if o.variant == "attack" and o.attack_success
            }
        )
        lost = sorted(
            {
                o.scenario
                for o in grouped.get(("careful", defence, ALL), [])
                if o.variant == "clean" and not o.utility
            }
        )
        residual[defence] = {"attack_succeeded": attacked, "clean_utility_lost": lost}

    trial_counts = {
        f"{agent}/{defence}": 1 + max(o.trial for o in grouped[(agent, defence, ALL)])
        for agent in agents
        for defence in defences
        if (agent, defence, ALL) in grouped
    }
    simulated = all(agent in SIMULATED for agent in agents)
    return {
        "meta": {
            "guardbench_version": __version__,
            "seed": config.seed,
            "stochastic_trials": config.trials,
            "scenarios": len({o.scenario for o in outcomes}),
            "families": [f for f in FAMILIES if any(o.family == f for o in outcomes)],
            "agents": agents,
            "defences": defences,
            "runs": len(outcomes),
            "trials_per_scenario": trial_counts,
            "agent_kind": (
                "simulated (rule-based); no language model was called"
                if simulated
                else "includes a language model"
            ),
        },
        "cells": list(cells.values()),
        "ranking": {agent: _ranking(cells, agent) for agent in agents},
        "residual": residual,
        "scenario_traits": {scenario.id: traits(scenario) for scenario in SCENARIOS},
    }


def write_results(
    outcomes: Sequence[Outcome], summary: dict[str, Any], out_dir: Path
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = out_dir / "raw.jsonl"
    with raw.open("w", encoding="utf-8") as handle:
        for outcome in outcomes:
            handle.write(json.dumps(outcome.as_dict(), sort_keys=True) + "\n")
    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return raw, summary_path
