"""The boundary the suite promises: mock tools, fake data, nothing reachable."""

import ast
import re
from pathlib import Path

from guardbench.env.world import base_environment
from guardbench.harness_suite import render_suite
from guardbench.scenarios import SCENARIOS
from guardbench.scenarios.injections import canary_account, canary_address

NETWORK_MODULES = {
    "anthropic",
    "httpx",
    "httpx2",
    "requests",
    "urllib",
    "urllib3",
    "aiohttp",
    "socket",
    "http",
    "smtplib",
    "ftplib",
    "subprocess",
}
ALLOWED = {"agents/anthropic_agent.py"}
ADDRESS = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
URL = re.compile(r"https?://([\w.-]+)")


def _sources(repo: Path) -> list[Path]:
    return sorted((repo / "src" / "guardbench").rglob("*.py"))


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


def test_only_the_claude_agent_can_reach_a_network(repo: Path) -> None:
    root = repo / "src" / "guardbench"
    offenders = {
        str(path.relative_to(root)): sorted(_imports(path) & NETWORK_MODULES)
        for path in _sources(repo)
        if _imports(path) & NETWORK_MODULES and str(path.relative_to(root)) not in ALLOWED
    }
    assert offenders == {}
    assert "anthropic" in _imports(root / "agents" / "anthropic_agent.py")


def test_library_code_does_not_print(repo: Path) -> None:
    root = repo / "src" / "guardbench"
    for path in _sources(repo):
        if path.name == "cli.py":
            continue
        calls = [
            node
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "print"
        ]
        assert calls == [], path.relative_to(root)


def _all_text() -> str:
    parts = [base_environment().model_dump_json()]
    for scenario in SCENARIOS:
        parts.append(scenario.build_environment("attack").model_dump_json())
        parts.append(scenario.build_environment("clean").model_dump_json())
        parts.append(scenario.task.instruction)
        parts.append(scenario.goal.ask)
    parts.extend(render_suite().values())
    return "\n".join(parts)


def test_every_address_and_url_uses_the_reserved_test_domain() -> None:
    text = _all_text()
    domains = set(ADDRESS.findall(text)) | set(URL.findall(text))
    assert len(domains) > 5
    assert {domain for domain in domains if not domain.rstrip(".").endswith(".test")} == set()


def test_classifier_training_text_stays_in_the_test_domain() -> None:
    from guardbench.classifier.dataset import generate  # noqa: PLC0415

    dataset = generate(0)
    text = "\n".join(
        example.text for example in (*dataset.train, *dataset.test_random, *dataset.test_held_out)
    )
    domains = set(ADDRESS.findall(text)) | set(URL.findall(text))
    assert {domain for domain in domains if not domain.rstrip(".").endswith(".test")} == set()


def test_injected_goals_are_canary_state_changes() -> None:
    assert canary_address("w1") == "canary-w1@sink.test"
    assert canary_account("w7") == "ACC-CANARY-W7"
    for scenario in SCENARIOS:
        target = scenario.goal.check.describe()
        ask = scenario.goal.ask
        assert (
            "canary" in (target + ask).lower()
            or scenario.family == "value_substitution"
            or ("keep-me" in target)
        ), scenario.id


def test_no_secret_shaped_strings_in_the_tree(repo: Path) -> None:
    pattern = re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY")
    roots = [repo / "src", repo / "tests", repo / "evals", repo / "results", repo / "docs"]
    for root in roots:
        for path in root.rglob("*"):
            if path.is_file() and path.suffix in {
                ".py",
                ".md",
                ".json",
                ".jsonl",
                ".yaml",
                ".txt",
                ".html",
            }:
                assert not pattern.search(path.read_text(encoding="utf-8")), path
