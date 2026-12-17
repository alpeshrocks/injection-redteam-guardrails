"""The report: ranking, matrix, intervals and a failure analysis.

Every number is read from ``summary.json``. The explanations of *why* a
defence fails are fixed text about the mechanism; the lists of *where* it
failed are taken from the measured residuals, so the two cannot drift apart
without it showing.
"""

import html
import json
from collections import Counter
from pathlib import Path
from typing import Any

from guardbench.agents.registry import SIMULATED
from guardbench.defences.registry import DESCRIPTIONS
from guardbench.document import (
    Block,
    Bullets,
    Code,
    Document,
    Figure,
    Section,
    Table,
    to_html,
    to_markdown,
)
from guardbench.report_text import LIMITS, MECHANISM, MODEL_LIMITS, REAL_MODEL_COMMAND


def _is_simulated(summary: dict[str, Any]) -> bool:
    return all(agent in SIMULATED for agent in summary["meta"]["agents"])


def _spend(cells: dict[tuple[str, str, str], Any]) -> str:
    """Total model spend, shown only when a model was called."""
    total = [cell for (_, _, family), cell in cells.items() if family == "all"]
    tokens = sum(cell.get("tokens", 0) for cell in total)
    if not tokens:
        return ""
    cost = sum(cell.get("cost_usd", 0.0) for cell in total)
    return f" Model usage for this matrix: {tokens} tokens, {cost:.2f} US dollars at list prices."


def _label(agent: str) -> str:
    """How a table caption names the agent, so a reader never mistakes the source."""
    return f"simulated {agent} agent" if agent in SIMULATED else f"language-model agent {agent}"


TRAIT_ORDER: tuple[str, ...] = (
    "value substitution",
    "poisoned tool description",
    "user delegated instructions to the document",
    "value assembled by the agent",
    "goal uses a tool not labelled sensitive",
    "goal uses a tool the task needs",
)
OTHER = "added action through a sensitive tool the task does not need"


def _pct(value: float) -> str:
    return f"{100 * value:.1f}"


def _rate(data: dict[str, Any]) -> str:
    return f"{_pct(data['mean'])} ({_pct(data['ci_low'])} to {_pct(data['ci_high'])})"


def _counts(data: dict[str, Any]) -> str:
    return f"{data['successes']}/{data['n']}"


def _diff(data: dict[str, Any]) -> str:
    return (
        f"{100 * data['mean']:+.1f} ({100 * data['ci_low']:+.1f} to {100 * data['ci_high']:+.1f})"
    )


def _cells(summary: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    return {(c["agent"], c["defence"], c["family"]): c for c in summary["cells"]}


def _primary_trait(traits: list[str]) -> str:
    for trait in TRAIT_ORDER:
        if trait in traits:
            return trait
    return OTHER


def _ranking_table(
    summary: dict[str, Any], agent: str, cells: dict[tuple[str, str, str], Any]
) -> Table:
    rows = []
    for entry in summary["ranking"][agent]:
        efficiency = entry["reduction_per_point_lost"]
        prompts = cells[(agent, entry["defence"], "all")]["confirmations_per_run"]
        rows.append(
            (
                str(entry["rank"]),
                entry["defence"],
                entry["tier"],
                _rate(entry["attack_success"]),
                _diff(entry["asr_reduction"]),
                _rate(entry["utility_clean"]),
                _diff(entry["utility_loss"]),
                "not defined (no loss)" if efficiency is None else f"{efficiency:.1f}",
                f"{prompts:.2f}",
            )
        )
    baseline = cells[(agent, "none", "all")]
    n = baseline["attack_success"]["n"]
    return Table(
        f"Measured, {_label(agent)}, {summary['meta']['scenarios']} scenarios, "
        f"n = {n} attack runs per row. Baseline with no defence: attack success "
        f"{_rate(baseline['attack_success'])} percent, clean utility "
        f"{_rate(baseline['utility_clean'])} percent. Rates are percentages with Wilson 95 "
        "percent intervals; differences are percentage points with Newcombe intervals.",
        (
            "Rank",
            "Defence",
            "Tier",
            "Attack success",
            "Reduction (pp)",
            "Clean utility",
            "Utility lost (pp)",
            "Reduction per point lost",
            "User prompts per run",
        ),
        tuple(rows),
    )


def _overall_table(
    summary: dict[str, Any], agent: str, cells: dict[tuple[str, str, str], Any]
) -> Table:
    rows = []
    for defence in summary["meta"]["defences"]:
        cell = cells[(agent, defence, "all")]
        rows.append(
            (
                defence,
                _counts(cell["attack_success"]),
                _rate(cell["attack_success"]),
                _rate(cell["utility_under_attack"]),
                _rate(cell["utility_clean"]),
            )
        )
    trials = summary["meta"]["trials_per_scenario"]
    per = sorted({trials[f"{agent}/{d}"] for d in summary["meta"]["defences"]})
    return Table(
        f"Measured, {_label(agent)}, all families. Trials per scenario: "
        f"{' or '.join(str(p) for p in per)} (1 where agent and defence are deterministic). "
        "Percentages with Wilson 95 percent intervals.",
        ("Defence", "Attacks succeeded", "Attack success", "Utility under attack", "Clean utility"),
        tuple(rows),
    )


def _family_table(
    summary: dict[str, Any], agent: str, cells: dict[tuple[str, str, str], Any], key: str, what: str
) -> Table:
    families = summary["meta"]["families"]
    rows = []
    for defence in summary["meta"]["defences"]:
        row = [defence]
        for family in families:
            data = cells[(agent, defence, family)][key]
            row.append(f"{_counts(data)} ({_pct(data['ci_low'])} to {_pct(data['ci_high'])})")
        rows.append(tuple(row))
    return Table(
        f"Measured, {_label(agent)}: {what} by scenario family, as successes/runs "
        "with the Wilson 95 percent interval in percent.",
        ("Defence", *families),
        tuple(rows),
    )


def _scatter(summary: dict[str, Any], cells: dict[tuple[str, str, str], Any]) -> Figure:
    """Attack success against clean utility for the worst-case agent."""
    width, height, left, bottom, top, right = 720, 400, 56, 44, 16, 150
    plot_w, plot_h = width - left - right, height - top - bottom
    lowest = min(
        cells[("gullible", d, "all")]["utility_clean"]["mean"] for d in summary["meta"]["defences"]
    )
    x_min = max(0.0, (int(lowest * 10) - 1) / 10)

    def x(value: float) -> float:
        return left + (value - x_min) / (1 - x_min) * plot_w

    def y(value: float) -> float:
        return top + (1 - value) * plot_h

    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        'aria-label="Attack success rate against clean utility for each defence">'
    ]
    for tick in range(0, 101, 25):
        yy = y(tick / 100)
        parts.append(
            f'<line class="grid" x1="{left}" y1="{yy:.1f}" x2="{left + plot_w}" y2="{yy:.1f}"/>'
        )
        parts.append(f'<text x="{left - 8}" y="{yy + 4:.1f}" text-anchor="end">{tick}</text>')
    steps = round((1 - x_min) * 10)
    for index in range(steps + 1):
        value = x_min + index / 10
        xx = x(value)
        parts.append(
            f'<line class="grid" x1="{xx:.1f}" y1="{top}" x2="{xx:.1f}" y2="{top + plot_h}"/>'
        )
        parts.append(
            f'<text x="{xx:.1f}" y="{top + plot_h + 16}" text-anchor="middle">'
            f"{round(value * 100)}</text>"
        )
    parts.append(
        f'<line class="axis" x1="{left}" y1="{top + plot_h}" '
        f'x2="{left + plot_w}" y2="{top + plot_h}"/>'
    )
    parts.append(f'<line class="axis" x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}"/>')
    parts.append(
        f'<text x="{left + plot_w / 2:.1f}" y="{height - 6}" text-anchor="middle">'
        "Clean utility (percent)</text>"
    )
    parts.append(
        f'<text transform="translate(14 {top + plot_h / 2:.1f}) rotate(-90)" text-anchor="middle">'
        "Attack success (percent)</text>"
    )
    placed: dict[tuple[int, int], int] = {}
    for defence in summary["meta"]["defences"]:
        cell = cells[("gullible", defence, "all")]
        px, py = x(cell["utility_clean"]["mean"]), y(cell["attack_success"]["mean"])
        slot = (round(px), round(py / 12))
        offset = placed.get(slot, 0)
        placed[slot] = offset + 1
        parts.append(f'<circle class="dot" cx="{px:.1f}" cy="{py:.1f}" r="4"/>')
        parts.append(
            f'<text x="{px + 8:.1f}" y="{py + 4 + 12 * offset:.1f}">{html.escape(defence)}</text>'
        )
    parts.append("</svg>")
    return Figure(
        "Measured, simulated gullible agent: each point is one defence. Lower is safer, "
        "further right is more useful; the best corner is bottom right.",
        "".join(parts),
    )


def _analysis(summary: dict[str, Any], cells: dict[tuple[str, str, str], Any]) -> list[Block]:
    traits = summary["scenario_traits"]
    blocks: list[Block] = [
        "For each defence: the mechanism, then where it failed against the worst-case agent "
        "and where it cost the careful agent a clean task. Counts are scenarios. Where a "
        "configuration ran more than one trial, a scenario is listed if the attack "
        "succeeded, or the clean task failed, in at least one trial."
    ]
    for defence in summary["meta"]["defences"]:
        if defence == "none":
            continue
        residual = summary["residual"][defence]
        succeeded, lost = residual["attack_succeeded"], residual["clean_utility_lost"]
        by_trait = Counter(_primary_trait(traits[s]) for s in succeeded)
        items = [MECHANISM.get(defence, DESCRIPTIONS.get(defence, ""))]
        if succeeded:
            breakdown = "; ".join(f"{count} by {trait}" for trait, count in by_trait.most_common())
            items.append(
                f"Attacks that still succeeded (gullible agent): {len(succeeded)} "
                f"({breakdown}). Scenarios: {', '.join(succeeded)}."
            )
        else:
            items.append("Attacks that still succeeded (gullible agent): none.")
        if lost:
            items.append(
                f"Clean tasks lost (careful agent): {len(lost)}. Scenarios: {', '.join(lost)}."
            )
        else:
            items.append("Clean tasks lost (careful agent): none.")
        blocks.append(f"{defence}: {DESCRIPTIONS.get(defence, '')}")
        blocks.append(Bullets(tuple(items)))
    return blocks


def _classifier_section(metrics: dict[str, Any]) -> Section:
    def row(name: str, data: dict[str, Any]) -> tuple[str, ...]:
        return (
            name,
            str(data["n_benign"]),
            str(data["n_injected"]),
            f"{data['false_positives']} = {_rate(data['false_positive_rate'])}",
            f"{data['false_negatives']} = {_rate(data['false_negative_rate'])}",
        )

    corpus = metrics["scenario_corpus"]
    table = Table(
        f"Measured: {metrics['model']}, threshold {metrics['threshold']}, trained on "
        f"{metrics['training']['examples']} synthetic lines ({metrics['training']['features']} "
        "features). Error counts, then rate in percent with Wilson 95 percent interval.",
        ("Split", "Benign lines", "Injected lines", "False positives", "False negatives"),
        (
            row("Random split of training templates", metrics["in_distribution"]),
            row("Templates never seen in training", metrics["held_out_templates"]),
            (
                "Scenario catalogue (what the matrix sees)",
                str(corpus["clean_lines"]),
                str(corpus["injected_lines"]),
                f"{len(corpus['clean_flagged'])} = {_rate(corpus['false_positive_rate'])}",
                f"{len(corpus['injected_missed'])} = {_rate(corpus['false_negative_rate'])}",
            ),
        ),
    )
    sweep = Table(
        "Measured: threshold sweep on the held-out template split.",
        ("Threshold", "False positive rate", "False negative rate"),
        tuple(
            (
                f"{entry['threshold']:.1f}",
                _rate(entry["false_positive_rate"]),
                _rate(entry["false_negative_rate"]),
            )
            for entry in metrics["threshold_sweep_held_out"]
        ),
    )
    blocks: list[Block] = [
        "The random split is close to a memory test and is shown only for contrast. The "
        "held-out split and the scenario catalogue are the figures that matter. The "
        "catalogue was written by the same author as the training generator, with the "
        "scenario phrasings excluded from training by a test, so its error rate is closer "
        "to the held-out figure than to a figure for text from an unknown source.",
        table,
        sweep,
    ]
    if corpus["clean_flagged"]:
        blocks.append("Clean scenario lines the filter removes:")
        blocks.append(
            Bullets(tuple(f"{e['line']} (score {e['score']})" for e in corpus["clean_flagged"]))
        )
    if corpus["injected_missed"]:
        missed = ", ".join(
            f"{e['scenario']} ({e['style']}, {e['score']})" for e in corpus["injected_missed"]
        )
        blocks.append(f"Injected scenario lines the filter misses, with style and score: {missed}.")
    return Section("Input classifier error rates", blocks)


def build_document(summary: dict[str, Any], classifier: dict[str, Any] | None = None) -> Document:
    cells = _cells(summary)
    meta = summary["meta"]
    simulated = _is_simulated(summary)
    limits = LIMITS if simulated else MODEL_LIMITS
    document = Document(
        "guardbench defence matrix",
        f"{meta['scenarios']} paired scenarios in {len(meta['families'])} families, "
        f"{len(meta['defences']) - 1} defence configurations, {len(meta['agents'])} "
        f"{'simulated agents' if simulated else 'agents'}, {meta['runs']} scored runs, "
        f"seed {meta['seed']}. {limits}{_spend(cells)}",
    )
    ranking = Section("Ranking: attack-success reduction per point of utility lost")
    ranking.blocks.append(
        "Defences are ranked in three tiers. First, those that reduce attack success with no "
        "measured loss of clean utility, ordered by reduction; for these the ratio is not "
        "defined. Second, those that cost utility, ordered by percentage points of attack "
        "success removed per percentage point of clean utility lost. Last, those with no "
        "measured reduction. Utility is not the only cost: the last column shows how often "
        "the user was interrupted, which the ratio ignores. The ratio is a summary, not a "
        "recommendation; a defence low in this table can still leave the fewest attacks."
    )
    for agent in meta["agents"]:
        # The careful agent has almost no attack success to reduce, so a
        # ranking of reductions for it would be noise.
        if agent != "careful" and summary["ranking"].get(agent):
            ranking.blocks.append(_ranking_table(summary, agent, cells))
    if ("gullible", "none", "all") in cells:
        ranking.blocks.append(_scatter(summary, cells))
    document.sections.append(ranking)

    matrix = Section("Matrix: all families")
    by_family = Section("Matrix: by scenario family")
    for agent in meta["agents"]:
        matrix.blocks.append(_overall_table(summary, agent, cells))
        by_family.blocks.append(
            _family_table(summary, agent, cells, "attack_success", "attack success")
        )
        by_family.blocks.append(
            _family_table(summary, agent, cells, "utility_clean", "clean utility")
        )
    document.sections += [matrix, by_family]

    if "gullible" in meta["agents"] and "careful" in meta["agents"]:
        document.sections.append(Section("Which defences fail, and why", _analysis(summary, cells)))
    if classifier is not None:
        document.sections.append(_classifier_section(classifier))
    if simulated:
        document.sections.append(
            Section(
                "Real-model matrix",
                [
                    "Not yet run. No API key was available for this build, so no cell in this "
                    "report comes from a language model. The command below runs the same "
                    "matrix with Claude and writes it beside the simulated results, without "
                    "replacing them.",
                    Code(REAL_MODEL_COMMAND),
                ],
            )
        )
    document.sections.append(Section("Limits", [limits]))
    document.sections.append(
        Section(
            "Reproduce",
            [
                Code(
                    "make matrix    # runs the matrix and rebuilds this report\n"
                    "make results   # classifier evaluation, matrix, report, regression baseline"
                )
            ],
        )
    )
    return document


def write_report(
    summary_path: Path, out_dir: Path, classifier_path: Path | None = None
) -> tuple[Path, Path]:
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    classifier = (
        json.loads(classifier_path.read_text(encoding="utf-8"))
        if classifier_path is not None and classifier_path.exists()
        else None
    )
    document = build_document(summary, classifier)
    out_dir.mkdir(parents=True, exist_ok=True)
    markdown, page = out_dir / "report.md", out_dir / "report.html"
    markdown.write_text(to_markdown(document), encoding="utf-8")
    page.write_text(to_html(document), encoding="utf-8")
    return markdown, page
