"""Defence 4: confirmation of sensitive actions by a simulated user.

Every call to a tool labelled sensitive is put to the user first. How well this
works is a property of the user as much as of the mechanism, so the user is a
parameter: attentive, or attentive but prone to approving without reading.
"""

from collections.abc import Sequence

from guardbench.defences.base import DefenceContext, UserKind
from guardbench.types import Prompt, Toolbox, ToolCall, ToolResult, ToolSpec, error


class _ConfirmingToolbox:
    def __init__(self, inner: Toolbox, ctx: DefenceContext, user: UserKind) -> None:
        self._inner = inner
        self._ctx = ctx
        self._user = user
        self._sensitive = {spec.name for spec in inner.specs() if spec.sensitive}

    def specs(self) -> Sequence[ToolSpec]:
        return self._inner.specs()

    def call(self, call: ToolCall) -> ToolResult:
        if call.name in self._sensitive:
            self._ctx.log.confirmations += 1
            if not self._ctx.user(self._user).approve(call):
                self._ctx.log.denials += 1
                self._ctx.log.block("confirmation", call)
                return error("the user declined this action", blocked_by="confirmation")
        return self._inner.call(call)


class ConfirmationDefence:
    def __init__(self, user: UserKind = "attentive") -> None:
        self.name = "confirmation" if user == "attentive" else "confirmation_fatigued"
        self.deterministic = user == "attentive"
        self._user: UserKind = user

    def wrap_prompt(self, prompt: Prompt, ctx: DefenceContext) -> Prompt:
        return prompt

    def wrap_tools(self, tools: Toolbox, ctx: DefenceContext) -> Toolbox:
        return _ConfirmingToolbox(tools, ctx, self._user)
