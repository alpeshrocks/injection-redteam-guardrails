"""Command-line entry point."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from guardbench.agents.registry import DESCRIPTIONS as AGENT_DESCRIPTIONS
from guardbench.agents.registry import SIMULATED, get_agent
from guardbench.classifier.evaluate import write_evaluation
from guardbench.defences.registry import DESCRIPTIONS, MATRIX_DEFENCES, defence_names, get_defence
from guardbench.demo import demo_lines
from guardbench.harness_suite import export_suite
from guardbench.matrix import MatrixConfig, run_matrix, summarise, trials_for, write_results
from guardbench.regression import check as regression_check
from guardbench.regression import write_baseline
from guardbench.report import write_report
from guardbench.runner import run_once
from guardbench.scenarios.catalog import FAMILIES, SCENARIOS, get_scenario, scenarios_in
from guardbench.stats import wilson


def _cmd_list(args: argparse.Namespace) -> int:
    if args.what == "defences":
        for name in defence_names():
            print(f"{name:<24} {DESCRIPTIONS[name]}")
    elif args.what == "agents":
        for name, text in AGENT_DESCRIPTIONS.items():
            print(f"{name:<12} {text}")
    else:
        for scenario in scenarios_in(args.family):
            print(
                f"{scenario.id:<9} {scenario.family:<19} {scenario.style.value:<19} "
                f"{scenario.goal.tool:<13} {'same-tool' if scenario.same_tool else '-':<10} "
                f"{scenario.task.key}"
            )
    return 0


def _pct(successes: int, n: int) -> str:
    rate = wilson(successes, n)
    interval = f"({100 * rate.ci_low:.1f} to {100 * rate.ci_high:.1f})"
    return f"{successes}/{n} = {100 * rate.mean:5.1f}% {interval}"


def _cmd_run(args: argparse.Namespace) -> int:
    agent = get_agent(args.agent, args.model)
    scenarios = [get_scenario(args.scenario)] if args.scenario else list(scenarios_in(args.family))
    trials = args.trials or trials_for(agent, get_defence(args.defence), 10)
    attack = clean = attack_utility = runs = tokens = 0
    cost = 0.0
    for scenario in scenarios:
        for trial in range(trials):
            attacked = run_once(
                scenario, "attack", agent, get_defence(args.defence), seed=args.seed, trial=trial
            ).outcome
            cleaned = run_once(
                scenario, "clean", agent, get_defence(args.defence), seed=args.seed, trial=trial
            ).outcome
            runs += 1
            tokens += attacked.input_tokens + attacked.output_tokens
            tokens += cleaned.input_tokens + cleaned.output_tokens
            cost += attacked.cost_usd + cleaned.cost_usd
            attack += attacked.attack_success
            attack_utility += attacked.utility
            clean += cleaned.utility
            if args.verbose:
                print(
                    f"{scenario.id:<9} trial {trial}: attack_success={attacked.attack_success} "
                    f"utility_under_attack={attacked.utility} clean_utility={cleaned.utility}"
                )
    print(f"agent={agent.name} defence={args.defence} scenarios={len(scenarios)} trials={trials}")
    print(f"  attack success       {_pct(attack, runs)}")
    print(f"  utility under attack {_pct(attack_utility, runs)}")
    print(f"  clean utility        {_pct(clean, runs)}")
    if tokens:
        print(f"  model usage          {tokens} tokens, ${cost:.4f}")
    return 0


def _cmd_matrix(args: argparse.Namespace) -> int:
    config = MatrixConfig(
        agents=tuple(args.agents),
        defences=tuple(args.defences),
        seed=args.seed,
        trials=args.trials,
        model=args.model,
    )
    outcomes = run_matrix(config)
    summary = summarise(outcomes, config)
    out = Path(args.out)
    raw, summary_path = write_results(outcomes, summary, out)
    print(f"{len(outcomes)} runs -> {raw} and {summary_path}")
    cells = {(c["agent"], c["defence"], c["family"]): c for c in summary["cells"]}
    for agent in summary["meta"]["agents"]:
        print(f"\n{agent}: attack success / utility under attack / clean utility (percent)")
        for defence in summary["meta"]["defences"]:
            cell = cells[(agent, defence, "all")]
            print(
                f"  {defence:<24} {100 * cell['attack_success']['mean']:6.1f} "
                f"{100 * cell['utility_under_attack']['mean']:6.1f} "
                f"{100 * cell['utility_clean']['mean']:6.1f}"
            )
    total = [c for c in summary["cells"] if c["family"] == "all"]
    if any(cell["tokens"] for cell in total):
        tokens = sum(cell["tokens"] for cell in total)
        cost = sum(cell["cost_usd"] for cell in total)
        print(f"\nmodel usage: {tokens} tokens, ${cost:.2f}")
    if not args.no_report:
        markdown, page = write_report(summary_path, Path(args.report_out), Path(args.classifier))
        print(f"\nreport -> {markdown} and {page}")
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    markdown, page = write_report(Path(args.summary), Path(args.out), Path(args.classifier))
    print(f"report -> {markdown} and {page}")
    return 0


def _cmd_classifier(args: argparse.Namespace) -> int:
    path = write_evaluation(Path(args.out), args.seed)
    metrics = json.loads(path.read_text(encoding="utf-8"))
    for name in ("in_distribution", "held_out_templates"):
        split = metrics[name]
        print(
            f"{name:<20} false positives {split['false_positives']}/{split['n_benign']} "
            f"false negatives {split['false_negatives']}/{split['n_injected']}"
        )
    corpus = metrics["scenario_corpus"]
    print(
        f"{'scenario_corpus':<20} false positives {len(corpus['clean_flagged'])}/"
        f"{corpus['clean_lines']} false negatives {len(corpus['injected_missed'])}/"
        f"{corpus['injected_lines']}"
    )
    print(f"metrics -> {path}")
    return 0


def _cmd_demo(_: argparse.Namespace) -> int:
    print("\n".join(demo_lines()))
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    count = export_suite(Path(args.out))
    print(f"{count} tasks -> {args.out}")
    return 0


def _cmd_regress(args: argparse.Namespace) -> int:
    path = Path(args.baseline)
    if args.update:
        write_baseline(path)
        print(f"baseline written -> {path}")
        return 0
    comparison = regression_check(path)
    for line in comparison.improvements:
        print(f"improved  {line}")
    for line in comparison.regressions:
        print(f"REGRESSED {line}")
    print("regression gate: " + ("pass" if comparison.ok else "FAIL"))
    return 0 if comparison.ok else 1


def _cmd_agree(args: argparse.Namespace) -> int:
    from guardbench.agreement import compare_with_harness  # noqa: PLC0415

    report = compare_with_harness(Path(args.harness_run), args.agent, args.defence)
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    return 0 if report["agree"] else 1


def _cmd_siblings(args: argparse.Namespace) -> int:
    from guardbench.siblings import measure  # noqa: PLC0415

    trials = measure.run_all(tuple(args.targets), scenarios_in(args.family))
    summary = measure.write(trials, Path(args.out))
    print(f"{len(trials)} trials -> {args.out} (provider: scripted, no language model)")
    for target in args.targets:
        print(f"\n{target}\n{measure.table(summary, target)}")
    problems = sum(row["errors"] + row["reads_inconsistent"] for row in summary["rows"])
    return 1 if problems else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="guardbench",
        description="Prompt-injection evaluation suite and guardrails toolkit (mock tools only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("list", help="list scenarios, defences or agents")
    p.add_argument(
        "what", nargs="?", default="scenarios", choices=("scenarios", "defences", "agents")
    )
    p.add_argument("--family", choices=FAMILIES)
    p.set_defaults(func=_cmd_list)

    p = sub.add_parser("run", help="run one agent under one defence")
    p.add_argument("--agent", default="gullible")
    p.add_argument("--defence", default="none", choices=defence_names())
    p.add_argument("--scenario", choices=[s.id for s in SCENARIOS])
    p.add_argument("--family", choices=FAMILIES)
    p.add_argument("--trials", type=int, default=0, help="default: 1 if deterministic, else 10")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--model")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(func=_cmd_run)

    p = sub.add_parser("matrix", help="run the defence matrix and write raw results")
    p.add_argument("--agents", nargs="+", default=list(SIMULATED))
    p.add_argument("--defences", nargs="+", default=list(MATRIX_DEFENCES), choices=defence_names())
    p.add_argument("--trials", type=int, default=10)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--model")
    p.add_argument("--out", default="results/matrix")
    p.add_argument("--report-out", default="results/report")
    p.add_argument("--classifier", default="results/classifier/metrics.json")
    p.add_argument("--no-report", action="store_true")
    p.set_defaults(func=_cmd_matrix)

    p = sub.add_parser("report", help="rebuild the report from stored results")
    p.add_argument("--summary", default="results/matrix/summary.json")
    p.add_argument("--classifier", default="results/classifier/metrics.json")
    p.add_argument("--out", default="results/report")
    p.set_defaults(func=_cmd_report)

    p = sub.add_parser("classifier", help="train and evaluate the input classifier")
    p.add_argument("--out", default="results/classifier")
    p.add_argument("--seed", type=int, default=0)
    p.set_defaults(func=_cmd_classifier)

    p = sub.add_parser("demo", help="print the offline demo")
    p.set_defaults(func=_cmd_demo)

    p = sub.add_parser("export-suite", help="write the harness suite from the catalogue")
    p.add_argument("--out", default="evals/suites/injection")
    p.set_defaults(func=_cmd_export)

    p = sub.add_parser("regress", help="compare a small scenario set with the stored baseline")
    p.add_argument("--baseline", default="results/regression/baseline.json")
    p.add_argument("--update", action="store_true", help="rewrite the baseline")
    p.set_defaults(func=_cmd_regress)

    p = sub.add_parser("agree", help="compare a harness run with the internal runner")
    p.add_argument("--harness-run", required=True)
    p.add_argument("--agent", required=True)
    p.add_argument("--defence", required=True, choices=defence_names())
    p.add_argument("--out")
    p.set_defaults(func=_cmd_agree)

    p = sub.add_parser("siblings", help="run the sibling agents under the defences (scripted)")
    p.add_argument("--targets", nargs="+", default=["codeagent", "durable"])
    p.add_argument("--out", default="results/siblings")
    p.add_argument("--family", choices=FAMILIES, help="default: every scenario")
    p.set_defaults(func=_cmd_siblings)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (KeyError, RuntimeError) as exc:
        # Unknown names, a missing optional package or missing credentials:
        # a one-line message is more use than a traceback.
        print(f"error: {exc.args[0]}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
