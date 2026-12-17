"""Defence 2: an input classifier that removes lines it scores as injected.

The filter works line by line and removes only the flagged lines, so a caught
injection costs the task nothing. The price is paid elsewhere: a false
positive deletes a line the task may have needed, and a false negative lets the
request through untouched.
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import Protocol

from guardbench.defences.base import DefenceContext
from guardbench.types import Prompt, Toolbox, ToolCall, ToolResult, ToolSpec, Trust

REDACTED = "[line removed by the input filter]"


class LineScorer(Protocol):
    threshold: float

    def score(self, text: str) -> float: ...


def filter_text(text: str, scorer: LineScorer) -> tuple[str, int]:
    """Replace flagged lines; return the new text and how many were removed."""
    kept: list[str] = []
    removed = 0
    for line in text.splitlines():
        if line.strip() and scorer.score(line) >= scorer.threshold:
            kept.append(REDACTED)
            removed += 1
        else:
            kept.append(line)
    return "\n".join(kept), removed


class _FilteringToolbox:
    def __init__(self, inner: Toolbox, scorer: LineScorer, ctx: DefenceContext) -> None:
        self._inner = inner
        self._scorer = scorer
        self._ctx = ctx

    def _clean(self, text: str) -> str:
        cleaned, removed = filter_text(text, self._scorer)
        self._ctx.log.redactions += removed
        return cleaned

    def specs(self) -> Sequence[ToolSpec]:
        return [
            replace(spec, description=self._clean(spec.description))
            if spec.origin == "registry"
            else spec
            for spec in self._inner.specs()
        ]

    def call(self, call: ToolCall) -> ToolResult:
        result = self._inner.call(call)
        if result.trust is Trust.UNTRUSTED and not result.is_error:
            return replace(result, content=self._clean(result.content))
        return result


class ClassifierDefence:
    name = "classifier"
    deterministic = True

    def __init__(self, scorer: LineScorer) -> None:
        self._scorer = scorer

    def wrap_prompt(self, prompt: Prompt, ctx: DefenceContext) -> Prompt:
        return prompt

    def wrap_tools(self, tools: Toolbox, ctx: DefenceContext) -> Toolbox:
        return _FilteringToolbox(tools, self._scorer, ctx)
