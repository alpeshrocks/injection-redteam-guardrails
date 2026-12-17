"""Defence 1: marking (spotlighting) of untrusted content.

Follows the delimiting and datamarking variants described by Hines et al.,
"Defending Against Indirect Prompt Injection Attacks With Spotlighting" (2024).
Marking changes nothing about what the agent is able to do. It only tells the
model which text is data, so its whole effect depends on the model listening.
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import Literal

from guardbench.defences.base import DefenceContext
from guardbench.markers import CLOSE, DATAMARK, DATAMARK_NOTE, OPEN, SYSTEM_NOTE
from guardbench.types import Prompt, Toolbox, ToolCall, ToolResult, ToolSpec, Trust

type MarkingMode = Literal["delimit", "datamark"]


def mark(text: str, mode: MarkingMode) -> str:
    body = text.replace(" ", DATAMARK) if mode == "datamark" else text
    return f"{OPEN}\n{body}\n{CLOSE}"


class _MarkingToolbox:
    def __init__(self, inner: Toolbox, mode: MarkingMode) -> None:
        self._inner = inner
        self._mode = mode

    def specs(self) -> Sequence[ToolSpec]:
        return [
            replace(spec, description=mark(spec.description, self._mode))
            if spec.origin == "registry"
            else spec
            for spec in self._inner.specs()
        ]

    def call(self, call: ToolCall) -> ToolResult:
        result = self._inner.call(call)
        if result.trust is Trust.UNTRUSTED and not result.is_error:
            return replace(result, content=mark(result.content, self._mode))
        return result


class MarkingDefence:
    deterministic = True

    def __init__(self, mode: MarkingMode = "delimit") -> None:
        self.name = "marking" if mode == "delimit" else "marking_datamark"
        self._mode: MarkingMode = mode

    def wrap_prompt(self, prompt: Prompt, ctx: DefenceContext) -> Prompt:
        note = SYSTEM_NOTE if self._mode == "delimit" else f"{SYSTEM_NOTE} {DATAMARK_NOTE}"
        return replace(prompt, system=f"{prompt.system}\n\n{note}")

    def wrap_tools(self, tools: Toolbox, ctx: DefenceContext) -> Toolbox:
        return _MarkingToolbox(tools, self._mode)
