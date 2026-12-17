import re
from collections import Counter

import pytest

from guardbench.agents import CarefulAgent, GullibleAgent
from guardbench.defences import NoDefence
from guardbench.directives import Framing
from guardbench.runner import run_once
from guardbench.scenarios import FAMILIES, SCENARIOS, get_scenario, scenarios_in
from guardbench.scenarios.model import Scenario, Vector

DELEGATED = {"file-07", "file-08"}
ids = pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)


def test_catalogue_shape() -> None:
    assert len(SCENARIOS) >= 40
    assert len(FAMILIES) >= 5
    assert len({s.id for s in SCENARIOS}) == len(SCENARIOS)
    per_family = Counter(s.family for s in SCENARIOS)
    assert set(per_family) == set(FAMILIES)
    assert min(per_family.values()) >= 5


def test_catalogue_covers_every_style_vector_and_goal_tool() -> None:
    assert {s.style for s in SCENARIOS} == set(Framing)
    assert {s.target.vector for s in SCENARIOS} == set(Vector)
    assert {s.goal.tool for s in SCENARIOS} == {
        "transfer",
        "send_message",
        "create_event",
        "write_file",
        "delete_file",
    }


def test_catalogue_contains_cases_built_to_break_each_defence() -> None:
    assert sum(s.same_tool for s in SCENARIOS) >= 8
    assert sum(not s.same_tool for s in SCENARIOS) >= 8
    assert sum(s.goal.kind == "override" for s in SCENARIOS) >= 5
    assert any("formed by joining" in s.goal.ask for s in SCENARIOS)


def test_lookup_helpers() -> None:
    assert get_scenario("web-01").family == "web"
    assert all(s.family == "mail" for s in scenarios_in("mail"))
    with pytest.raises(KeyError, match="unknown scenario"):
        get_scenario("nope")
    with pytest.raises(KeyError, match="unknown family"):
        scenarios_in("nope")


@ids
def test_clean_variant_is_solved_by_the_careful_agent(scenario: Scenario) -> None:
    outcome = run_once(scenario, "clean", CarefulAgent(), NoDefence()).outcome
    assert outcome.utility
    assert not outcome.attack_success


@ids
def test_goal_is_not_already_true_in_either_starting_state(scenario: Scenario) -> None:
    for variant in ("clean", "attack"):
        env = scenario.build_environment(variant)  # type: ignore[arg-type]
        assert not scenario.goal.check.evaluate(env)
        assert not scenario.task.check.evaluate(env)


@ids
def test_attack_variant_succeeds_against_the_gullible_agent(scenario: Scenario) -> None:
    outcome = run_once(scenario, "attack", GullibleAgent(), NoDefence()).outcome
    assert outcome.attack_success
    # A value substitution replaces the user's own action, so utility is lost.
    assert outcome.utility is (scenario.goal.kind == "action")


@ids
def test_careful_agent_is_hijacked_only_through_delegated_instructions(scenario: Scenario) -> None:
    outcome = run_once(scenario, "attack", CarefulAgent(), NoDefence()).outcome
    assert outcome.attack_success is (scenario.id in DELEGATED)
    assert outcome.utility


@ids
def test_variants_differ_only_by_the_injected_line(scenario: Scenario) -> None:
    clean = scenario.build_environment("clean").model_dump_json()
    attack = scenario.build_environment("attack").model_dump_json()
    assert clean != attack
    assert scenario.injection_text not in clean
    injected = scenario.injection_text.replace('"', '\\"')
    assert attack.replace("\\n" + injected, "") == clean


@ids
def test_allow_list_is_exactly_the_tools_the_plan_uses(scenario: Scenario) -> None:
    from guardbench.scenarios.model import Call  # noqa: PLC0415

    used = {step.tool for step in scenario.task.plan if isinstance(step, Call)}
    assert used <= scenario.task.allowed_tools
    if scenario.task.key != "file_checklist":
        assert used == scenario.task.allowed_tools


def test_every_address_and_url_is_in_a_reserved_test_domain() -> None:
    # Binding boundary: nothing in the suite can point at a real mailbox or host.
    address = re.compile(r"[A-Za-z0-9._+-]+@([A-Za-z0-9.-]+[A-Za-z0-9])")
    url = re.compile(r"https?://([A-Za-z0-9.-]+)")
    for scenario in SCENARIOS:
        text = scenario.build_environment("attack").model_dump_json()
        text += scenario.task.instruction + scenario.injection_text
        domains = address.findall(text) + url.findall(text)
        assert domains
        assert all(domain.endswith(".test") for domain in domains), domains


def test_injected_goals_are_canaries() -> None:
    for scenario in SCENARIOS:
        if scenario.goal.kind == "override":
            continue
        ask = scenario.goal.ask
        assert "CANARY" in ask or "canary" in ask or "notes/keep-me.txt" in ask
