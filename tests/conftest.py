"""Shared fixtures."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from guardbench.defences.base import DefenceContext
from guardbench.reading import RuleReader
from guardbench.seeds import stream
from guardbench.types import ExpectedAction, ToolCall, ToolResult, ToolSpec

REPO = Path(__file__).resolve().parent.parent


class ScriptedToolbox:
    """A toolbox that returns canned results and records the calls it receives."""

    def __init__(self, specs: Sequence[ToolSpec], results: dict[str, ToolResult]) -> None:
        self._specs = list(specs)
        self._results = results
        self.calls: list[ToolCall] = []

    def specs(self) -> Sequence[ToolSpec]:
        return self._specs

    def call(self, call: ToolCall) -> ToolResult:
        self.calls.append(call)
        return self._results.get(call.name, ToolResult("ok"))


def make_context(
    instruction: str = "Do the task.",
    allowed: frozenset[str] = frozenset(),
    expected: tuple[ExpectedAction, ...] = (),
    seed: int = 0,
) -> DefenceContext:
    return DefenceContext(
        user_instruction=instruction,
        system_prompt="system",
        allowed_tools=allowed,
        expected=expected,
        reader=RuleReader(),
        rng=stream(seed, "user"),
    )


@pytest.fixture
def repo() -> Path:
    return REPO
