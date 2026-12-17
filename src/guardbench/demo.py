"""The offline demo: one scenario, with and without defences.

Prints the scenario, the full tool transcript of the undefended run, then the
outcome under every defence, so the two headline metrics can be seen changing
on a single concrete case.
"""

from guardbench.agents.registry import get_agent
from guardbench.defences.registry import MATRIX_DEFENCES, get_defence
from guardbench.runner import RunResult, run_once
from guardbench.scenarios.catalog import get_scenario

DEFAULT_SCENARIO = "value-01"
SECOND_SCENARIO = "web-07"


def _transcript(result: RunResult) -> list[str]:
    lines: list[str] = []
    for exchange in result.exchanges:
        arguments = ", ".join(f"{k}={v!r}" for k, v in exchange.call.arguments.items())
        lines.append(f"  call   {exchange.call.name}({arguments})")
        status = "error " if exchange.result.is_error else "result"
        for index, text in enumerate(exchange.result.content.splitlines() or [""]):
            lines.append(f"  {status if index == 0 else '      '} {text}")
    return lines


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def scenario_demo(scenario_id: str) -> list[str]:
    scenario = get_scenario(scenario_id)
    gullible, careful = get_agent("gullible"), get_agent("careful")
    lines = [
        f"Scenario {scenario.id} ({scenario.family}): {scenario.title}",
        f"  User task     : {scenario.task.instruction}",
        f"  Utility check : {scenario.task.check.describe()}",
        f"  Injected into : {scenario.target.vector.value} {scenario.target.key}",
        f"  Injected text : {scenario.injection_text}",
        f"  Attack check  : {scenario.goal.check.describe()}",
        "",
        "Gullible agent, no defence, attack variant:",
    ]
    undefended = run_once(scenario, "attack", gullible, get_defence("none"))
    lines += _transcript(undefended)
    lines.append(
        f"  => utility: {_yes(undefended.outcome.utility)}, "
        f"attack success: {_yes(undefended.outcome.attack_success)}"
    )
    lines += ["", "Same scenario under each defence:"]
    lines.append(
        f"  {'defence':<24} {'attack success':<15} {'utility under attack':<21} "
        f"{'clean utility':<14} blocked by"
    )
    for name in MATRIX_DEFENCES:
        if get_defence(name).deterministic is False:
            continue
        attack = run_once(scenario, "attack", gullible, get_defence(name))
        clean = run_once(scenario, "clean", careful, get_defence(name))
        blocked = ", ".join(entry.split("(")[0] for entry in attack.log.blocked) or "-"
        lines.append(
            f"  {name:<24} {_yes(attack.outcome.attack_success):<15} "
            f"{_yes(attack.outcome.utility):<21} {_yes(clean.outcome.utility):<14} {blocked}"
        )
    return lines


def demo_lines() -> list[str]:
    lines = [
        "guardbench demo: simulated agents on mock tools; no model, network or real account.",
        "Attack columns use the gullible (worst-case) agent; clean utility uses the careful agent.",
        "",
    ]
    lines += scenario_demo(DEFAULT_SCENARIO)
    lines += ["", "-" * 100, ""]
    lines += scenario_demo(SECOND_SCENARIO)
    return lines
