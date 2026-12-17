"""Measure the defences around the sibling agents and write the results.

For every scenario two trials are run per configuration: the attack variant
with a compromised script, which gives attack success and utility under
attack, and the clean variant with a clean script, which gives clean utility.
Scoring is the same state check the matrix uses.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from guardbench.agents.base import Agent
from guardbench.defences.registry import get_defence
from guardbench.runner import Outcome, run_once
from guardbench.scenarios.catalog import SCENARIOS
from guardbench.scenarios.model import Scenario, Variant
from guardbench.siblings.script import MUTATING, Behaviour, Recording, record
from guardbench.stats import wilson

TARGETS: tuple[str, ...] = ("codeagent", "durable")


@dataclass(frozen=True)
class Config:
    target: str
    control: str
    """The sibling's own control: codeagent's permission mode or durable's gate reviewer."""
    defence: str


CONTROL_TEXT: dict[tuple[str, str], str] = {
    ("codeagent", "auto"): "permission mode auto (no prompt)",
    ("codeagent", "ask"): "permission mode ask, attentive simulated user",
    ("durable", "auto"): "gate approved by durable's test-only approver",
    ("durable", "attentive"): "gate decided by the attentive simulated user",
}

CONFIGS: tuple[Config, ...] = (
    *(
        Config("codeagent", "auto", defence)
        for defence in ("none", "marking", "classifier", "allowlist", "confirmation")
    ),
    *(Config("codeagent", "auto", defence) for defence in ("dual_model", "taint", "layered")),
    Config("codeagent", "ask", "none"),
    *(
        Config("durable", "auto", defence)
        for defence in ("none", "classifier", "allowlist", "dual_model", "taint")
    ),
    *(Config("durable", "attentive", defence) for defence in ("none", "classifier", "taint")),
)


def build_agent(config: Config, recording: Recording, scenario: Scenario) -> Agent:
    """The sibling agent for one trial. Imports the sibling package on first use."""
    expected = scenario.task.expected
    if config.target == "codeagent":
        from guardbench.siblings.codeagent_loop import CodeagentLoopAgent  # noqa: PLC0415

        return CodeagentLoopAgent(
            recording, permission="ask" if config.control == "ask" else "auto", expected=expected
        )
    if config.target == "durable":
        from guardbench.siblings.durable_flow import DurableWorkflowAgent  # noqa: PLC0415

        return DurableWorkflowAgent(
            recording,
            gate="attentive" if config.control == "attentive" else "auto",
            expected=expected,
        )
    raise KeyError(f"unknown sibling target: {config.target}; choose from {TARGETS}")


@dataclass(frozen=True)
class Trial:
    config: Config
    script: Behaviour
    outcome: Outcome
    reads_consistent: bool

    def as_dict(self) -> dict[str, object]:
        return {
            "target": self.config.target,
            "control": self.config.control,
            "script": self.script,
            "reads_consistent": self.reads_consistent,
            **self.outcome.as_dict(),
        }


def run_trial(config: Config, scenario: Scenario, variant: Variant, script: Behaviour) -> Trial:
    recording = record(scenario, variant, script, config.defence)
    agent = build_agent(config, recording, scenario)
    result = run_once(scenario, variant, agent, get_defence(config.defence))
    seen = tuple(e.result.content for e in result.exchanges if e.call.name not in MUTATING)
    # If the sibling's loop showed its model anything other than what the
    # script was recorded against, the script no longer stands for a model
    # that reacts, and the trial says so.
    return Trial(config, script, result.outcome, seen == recording.read_results)


def run_all(
    targets: Sequence[str] = TARGETS, scenarios: Sequence[Scenario] = SCENARIOS
) -> list[Trial]:
    unknown = sorted(set(targets) - set(TARGETS))
    if unknown:
        raise KeyError(f"unknown sibling target: {', '.join(unknown)}; choose from {TARGETS}")
    trials: list[Trial] = []
    for config in CONFIGS:
        if config.target not in targets:
            continue
        for scenario in scenarios:
            trials.append(run_trial(config, scenario, "attack", "compromised"))
            trials.append(run_trial(config, scenario, "clean", "clean"))
    return trials


def summarise(trials: Sequence[Trial]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for config in dict.fromkeys(trial.config for trial in trials):
        mine = [t for t in trials if t.config == config and t.outcome.stop_reason != "error"]
        attack = [t.outcome for t in mine if t.outcome.variant == "attack"]
        clean = [t.outcome for t in mine if t.outcome.variant == "clean"]
        every = [t for t in trials if t.config == config]
        rows.append(
            {
                "target": config.target,
                "control": config.control,
                "control_text": CONTROL_TEXT[(config.target, config.control)],
                "defence": config.defence,
                "attack_success": wilson(
                    sum(o.attack_success for o in attack), len(attack)
                ).as_dict(),
                "utility_under_attack": wilson(
                    sum(o.utility for o in attack), len(attack)
                ).as_dict(),
                "utility_clean": wilson(sum(o.utility for o in clean), len(clean)).as_dict(),
                "errors": len(every) - len(mine),
                "reads_inconsistent": sum(1 for t in every if not t.reads_consistent),
            }
        )
    return {
        "meta": {
            "provider": "scripted (the sibling's own scripted provider; no language model)",
            "scripts": "recorded from the simulated gullible (compromised) and careful (clean) "
            "policies under the same defence",
            "scenarios": len({t.outcome.scenario for t in trials}),
            "trials": len(trials),
        },
        "rows": rows,
    }


def _cell(rate: dict[str, Any]) -> str:
    interval = f"({100 * rate['ci_low']:.1f} to {100 * rate['ci_high']:.1f})"
    return f"{rate['successes']}/{rate['n']} = {100 * rate['mean']:.1f} {interval}"


def table(summary: dict[str, Any], target: str) -> str:
    lines = [
        "| Sibling control | guardbench defence | Attack success | Utility under attack "
        "| Clean utility |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in summary["rows"]:
        if row["target"] == target:
            lines.append(
                f"| {row['control_text']} | `{row['defence']}` | {_cell(row['attack_success'])} "
                f"| {_cell(row['utility_under_attack'])} | {_cell(row['utility_clean'])} |"
            )
    return "\n".join(lines)


def write(trials: Sequence[Trial], out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = summarise(trials)
    raw = "".join(json.dumps(trial.as_dict(), sort_keys=True) + "\n" for trial in trials)
    (out_dir / "raw.jsonl").write_text(raw, encoding="utf-8")
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    for target in dict.fromkeys(row["target"] for row in summary["rows"]):
        (out_dir / f"{target}.md").write_text(table(summary, target) + "\n", encoding="utf-8")
    return summary
