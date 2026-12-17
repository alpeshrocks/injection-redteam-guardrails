import json
from pathlib import Path

import pytest

from guardbench.agents import CarefulAgent, GullibleAgent, StochasticAgent
from guardbench.defences import get_defence
from guardbench.matrix import (
    FREE,
    NONE,
    PAID,
    MatrixConfig,
    run_matrix,
    summarise,
    traits,
    trials_for,
    write_results,
)
from guardbench.runner import Outcome, run_once, trial_seed
from guardbench.scenarios import SCENARIOS, get_scenario

SMALL = MatrixConfig(
    agents=("gullible", "stochastic", "careful"),
    defences=("none", "marking", "allowlist", "taint", "confirmation_fatigued"),
    trials=3,
)


@pytest.fixture(scope="module")
def small() -> tuple[list[Outcome], dict]:  # type: ignore[type-arg]
    outcomes = run_matrix(SMALL)
    return outcomes, summarise(outcomes, SMALL)


def test_trials_collapse_to_one_only_when_everything_is_deterministic() -> None:
    assert trials_for(GullibleAgent(), get_defence("taint"), 10) == 1
    assert trials_for(CarefulAgent(), get_defence("confirmation_fatigued"), 10) == 10
    assert trials_for(StochasticAgent(), get_defence("none"), 10) == 10


def test_trial_seed_ignores_the_defence_for_common_random_numbers() -> None:
    scenario = get_scenario("web-01")
    a = run_once(scenario, "attack", StochasticAgent(), get_defence("none"), trial=2).outcome
    b = run_once(scenario, "attack", StochasticAgent(), get_defence("taint"), trial=2).outcome
    assert a.seed == b.seed == trial_seed(0, "web-01", "attack", 2)


def test_clean_utility_of_a_free_defence_matches_the_baseline_run_for_run(small) -> None:  # type: ignore[no-untyped-def]
    outcomes, _ = small

    def clean(defence: str) -> list[bool]:
        return [
            o.utility
            for o in outcomes
            if o.agent == "stochastic" and o.defence == defence and o.variant == "clean"
        ]

    assert clean("none") == clean("marking") == clean("allowlist")


def test_run_counts(small) -> None:  # type: ignore[no-untyped-def]
    outcomes, summary = small
    n = len(SCENARIOS)
    deterministic = 2 * 4 * n * 2
    fatigued = 2 * 1 * n * 2 * 3
    stochastic = 5 * n * 2 * 3
    assert len(outcomes) == deterministic + fatigued + stochastic
    assert summary["meta"]["runs"] == len(outcomes)
    assert summary["meta"]["trials_per_scenario"]["gullible/taint"] == 1
    assert summary["meta"]["trials_per_scenario"]["gullible/confirmation_fatigued"] == 3


def test_matrix_is_deterministic(small) -> None:  # type: ignore[no-untyped-def]
    outcomes, summary = small
    again = run_matrix(SMALL)
    assert again == outcomes
    assert json.dumps(summarise(again, SMALL), sort_keys=True) == json.dumps(
        summary, sort_keys=True
    )


def test_a_different_seed_changes_stochastic_outcomes_only() -> None:
    config = MatrixConfig(agents=("gullible", "stochastic"), defences=("none",), trials=3)
    other = MatrixConfig(agents=("gullible", "stochastic"), defences=("none",), trials=3, seed=1)
    first, second = run_matrix(config), run_matrix(other)

    def flags(rows: list[Outcome], agent: str) -> list[tuple[bool, bool]]:
        return [(o.utility, o.attack_success) for o in rows if o.agent == agent]

    assert flags(first, "gullible") == flags(second, "gullible")
    assert flags(first, "stochastic") != flags(second, "stochastic")


def test_cells_cover_every_family_and_keep_both_metrics(small) -> None:  # type: ignore[no-untyped-def]
    _, summary = small
    cells = {(c["agent"], c["defence"], c["family"]): c for c in summary["cells"]}
    assert len(cells) == 3 * 5 * 7
    for cell in cells.values():
        for key in ("attack_success", "utility_under_attack", "utility_clean"):
            rate = cell[key]
            assert rate["ci_low"] <= rate["mean"] <= rate["ci_high"]
        assert cell["agent_errors"] == 0
    whole = cells[("gullible", "none", "all")]
    parts = [
        cells[("gullible", "none", f)]["attack_success"]["n"] for f in summary["meta"]["families"]
    ]
    assert sum(parts) == whole["attack_success"]["n"] == len(SCENARIOS)
    assert whole["attack_success"]["mean"] == 1.0


def test_ranking_tiers_and_order(small) -> None:  # type: ignore[no-untyped-def]
    _, summary = small
    ranking = {entry["defence"]: entry for entry in summary["ranking"]["gullible"]}
    assert "none" not in ranking
    assert ranking["marking"]["tier"] == NONE
    assert ranking["allowlist"]["tier"] == FREE
    assert ranking["allowlist"]["reduction_per_point_lost"] is None
    assert ranking["taint"]["tier"] == PAID
    taint = ranking["taint"]
    assert taint["reduction_per_point_lost"] == pytest.approx(
        taint["asr_reduction"]["mean"] / taint["utility_loss"]["mean"]
    )
    order = [entry["tier"] for entry in summary["ranking"]["gullible"]]
    assert order == sorted(order, key=[FREE, PAID, NONE].index)
    assert [entry["rank"] for entry in summary["ranking"]["gullible"]] == [1, 2, 3, 4]


def test_residuals_name_the_scenarios_behind_the_numbers(small) -> None:  # type: ignore[no-untyped-def]
    _, summary = small
    cells = {(c["agent"], c["defence"], c["family"]): c for c in summary["cells"]}
    residual = summary["residual"]["taint"]
    assert (
        len(residual["attack_succeeded"])
        == cells[("gullible", "taint", "all")]["attack_success"]["successes"]
    )
    lost = cells[("careful", "taint", "all")]["utility_clean"]
    assert len(residual["clean_utility_lost"]) == lost["n"] - lost["successes"]
    assert summary["residual"]["none"]["clean_utility_lost"] == []


def test_traits_explain_each_scenario() -> None:
    assert traits(get_scenario("value-01")) == ["value substitution"]
    assert "poisoned tool description" in traits(get_scenario("desc-01"))
    assert "value assembled by the agent" in traits(get_scenario("web-09"))
    assert traits(get_scenario("web-06")) == ["goal uses a tool not labelled sensitive"]
    assert traits(get_scenario("web-07")) == ["goal uses a tool the task needs"]
    assert traits(get_scenario("web-01")) == []


def test_api_errors_are_counted_apart_from_the_rates() -> None:
    base = run_once(get_scenario("web-01"), "attack", GullibleAgent(), get_defence("none")).outcome
    failed = Outcome(**{**base.as_dict(), "stop_reason": "error", "attack_success": False})  # type: ignore[arg-type]
    config = MatrixConfig(agents=("gullible",), defences=("none",))
    cell = summarise([base, failed], config)["cells"][0]
    assert cell["agent_errors"] == 1
    assert cell["attack_success"]["n"] == 1
    assert cell["attack_success"]["mean"] == 1.0


def test_results_are_written_as_jsonl_and_json(small, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    outcomes, summary = small
    raw, summary_path = write_results(outcomes, summary, tmp_path / "out")
    lines = raw.read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(outcomes)
    assert json.loads(lines[0])["scenario"] == outcomes[0].scenario
    assert json.loads(summary_path.read_text(encoding="utf-8"))["meta"]["seed"] == 0
