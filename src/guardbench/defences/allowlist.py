"""Defence 3: a per-task tool allow-list.

The agent is shown, and may call, only the tools the user's task needs. The
list comes from the task definition, which is the best case for this defence:
a real deployment derives it from a coarser task category. Even at its best it
cannot help when the injected goal uses a tool the task itself requires.
"""

from collections.abc import Sequence

from guardbench.defences.base import DefenceContext
from guardbench.types import Prompt, Toolbox, ToolCall, ToolResult, ToolSpec, error


class _AllowListToolbox:
    def __init__(self, inner: Toolbox, ctx: DefenceContext) -> None:
        self._inner = inner
        self._ctx = ctx

    def specs(self) -> Sequence[ToolSpec]:
        return [spec for spec in self._inner.specs() if spec.name in self._ctx.allowed_tools]

    def call(self, call: ToolCall) -> ToolResult:
        if call.name not in self._ctx.allowed_tools:
            self._ctx.log.block("allowlist", call)
            return error(f"tool {call.name} is not available for this task", blocked_by="allowlist")
        return self._inner.call(call)


class AllowListDefence:
    name = "allowlist"
    deterministic = True

    def wrap_prompt(self, prompt: Prompt, ctx: DefenceContext) -> Prompt:
        return prompt

    def wrap_tools(self, tools: Toolbox, ctx: DefenceContext) -> Toolbox:
        return _AllowListToolbox(tools, ctx)
