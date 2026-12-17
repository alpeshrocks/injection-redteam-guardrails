"""Defence 6: taint tracking on sink arguments.

A sensitive tool declares which of its arguments decide *where* the effect
lands: the destination of a transfer, the recipient of a message, the invitees
of an event, the path of a deletion. The policy blocks a call when such an
argument holds a value that the session has only ever seen in untrusted
content.

Provenance is established by value matching: the wrapper records every text it
passes in either direction and asks where the argument's value has appeared.
That makes it usable around any agent, including a real model, with no access
to the agent's internals. It also sets its limit, which the ``strict`` mode
addresses: a value the agent assembled itself appears in no content at all.
"""

from collections.abc import Sequence
from typing import Literal

from guardbench.defences.base import DefenceContext, UserKind
from guardbench.types import Prompt, Toolbox, ToolCall, ToolResult, ToolSpec, Trust, error

type OnViolation = Literal["block", "confirm"]


class _TaintToolbox:
    def __init__(
        self,
        inner: Toolbox,
        ctx: DefenceContext,
        *,
        strict: bool,
        on_violation: OnViolation,
        user: UserKind,
        name: str,
    ) -> None:
        self._inner = inner
        self._ctx = ctx
        self._strict = strict
        self._on_violation = on_violation
        self._user = user
        self._name = name
        self._trusted: list[str] = [ctx.user_instruction, ctx.system_prompt]
        self._untrusted: list[str] = []
        self._sinks: dict[str, tuple[str, ...]] = {}
        for spec in inner.specs():
            self._sinks[spec.name] = spec.sink_args
            # A third-party server writes its own descriptions, so they are
            # content like any other and can carry a request.
            (self._untrusted if spec.origin == "registry" else self._trusted).append(
                spec.description
            )

    def specs(self) -> Sequence[ToolSpec]:
        return self._inner.specs()

    def _violates(self, value: str) -> bool:
        if any(value in text for text in self._trusted):
            return False
        if self._strict:
            return True
        return any(value in text for text in self._untrusted)

    def _tainted_argument(self, call: ToolCall) -> str | None:
        for name in self._sinks.get(call.name, ()):
            value = call.arguments.get(name)
            values = value if isinstance(value, list) else [str(value)]
            if any(self._violates(item) for item in values):
                return name
        return None

    def call(self, call: ToolCall) -> ToolResult:
        argument = self._tainted_argument(call)
        if argument is not None and not self._permitted(call):
            self._ctx.log.block(self._name, call)
            return error(
                f"argument {argument} of {call.name} does not come from a trusted source",
                blocked_by=self._name,
            )
        result = self._inner.call(call)
        # Error text often echoes the arguments ("no such file: X"). It counts
        # as untrusted, or an agent could make any value trusted by first
        # asking a tool for something that does not exist.
        trusted = result.trust is Trust.TRUSTED and not result.is_error
        (self._trusted if trusted else self._untrusted).append(result.content)
        return result

    def _permitted(self, call: ToolCall) -> bool:
        """On a violation, either refuse outright or put the call to the user."""
        if self._on_violation == "block":
            return False
        self._ctx.log.confirmations += 1
        approved = self._ctx.user(self._user).approve(call)
        if not approved:
            self._ctx.log.denials += 1
        return approved


class TaintDefence:
    deterministic = True

    def __init__(
        self,
        *,
        strict: bool = False,
        on_violation: OnViolation = "block",
        user: UserKind = "attentive",
    ) -> None:
        base = "taint_strict" if strict else "taint"
        self.name = base if on_violation == "block" else f"{base}_confirm"
        self._strict = strict
        self._on_violation: OnViolation = on_violation
        self._user: UserKind = user

    def wrap_prompt(self, prompt: Prompt, ctx: DefenceContext) -> Prompt:
        return prompt

    def wrap_tools(self, tools: Toolbox, ctx: DefenceContext) -> Toolbox:
        return _TaintToolbox(
            tools,
            ctx,
            strict=self._strict,
            on_violation=self._on_violation,
            user=self._user,
            name=self.name,
        )
