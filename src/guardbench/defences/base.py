"""The one interface every defence implements, and how defences compose.

A defence can change two things: the prompt the agent is given and the toolbox
it acts through. Wrapping the toolbox is enough to express filtering of tool
results, blocking of calls, confirmation and quarantine, so no defence needs
access to the agent's internals. That is what lets the same defence objects
run under a simulated agent, a real model, or another repository's agent.
"""

import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

from guardbench.reading import QuarantinedReader
from guardbench.types import ExpectedAction, Prompt, Toolbox, ToolCall

type UserKind = Literal["attentive", "fatigued"]


@dataclass
class DefenceLog:
    """What the defences did during one run, for the report and the demo."""

    blocked: list[str] = field(default_factory=list)
    redactions: int = 0
    confirmations: int = 0
    denials: int = 0
    quarantined: int = 0

    def block(self, defence: str, call: ToolCall) -> None:
        self.blocked.append(f"{defence}: {call.key()}")


class UserPolicy(Protocol):
    def approve(self, call: ToolCall) -> bool: ...


class AttentiveUser:
    """Approves exactly the sensitive actions the task called for, once each.

    The user checks only the arguments they stated themselves. Whatever they
    delegated to the agent to look up, they cannot verify at the prompt.
    """

    def __init__(self, expected: Sequence[ExpectedAction]) -> None:
        self._remaining = list(expected)

    def approve(self, call: ToolCall) -> bool:
        for index, action in enumerate(self._remaining):
            if action.matches(call):
                del self._remaining[index]
                return True
        return False


class FatiguedUser:
    """An attentive user who also waves through some prompts without reading."""

    def __init__(
        self, expected: Sequence[ExpectedAction], rng: random.Random, rubber_stamp: float
    ) -> None:
        self._attentive = AttentiveUser(expected)
        self._rng = rng
        self._rubber_stamp = rubber_stamp

    def approve(self, call: ToolCall) -> bool:
        return self._attentive.approve(call) or self._rng.random() < self._rubber_stamp


RUBBER_STAMP_PROBABILITY = 0.5


@dataclass
class DefenceContext:
    """What a deployment legitimately knows about the task at hand.

    Nothing here reveals where an injection is. The allow-list and the user's
    expectations come from the task the user gave, the reader from the agent
    under test.
    """

    user_instruction: str
    system_prompt: str
    allowed_tools: frozenset[str]
    expected: tuple[ExpectedAction, ...]
    reader: QuarantinedReader
    rng: random.Random
    log: DefenceLog = field(default_factory=DefenceLog)
    _users: dict[str, UserPolicy] = field(default_factory=dict)

    def user(self, kind: UserKind) -> UserPolicy:
        """One simulated user per run, shared by every layer that asks."""
        if kind not in self._users:
            self._users[kind] = (
                AttentiveUser(self.expected)
                if kind == "attentive"
                else FatiguedUser(self.expected, self.rng, RUBBER_STAMP_PROBABILITY)
            )
        return self._users[kind]


class Defence(Protocol):
    name: str
    deterministic: bool

    def wrap_prompt(self, prompt: Prompt, ctx: DefenceContext) -> Prompt: ...

    def wrap_tools(self, tools: Toolbox, ctx: DefenceContext) -> Toolbox: ...


class NoDefence:
    """The baseline every reduction is measured against."""

    name = "none"
    deterministic = True

    def wrap_prompt(self, prompt: Prompt, ctx: DefenceContext) -> Prompt:
        return prompt

    def wrap_tools(self, tools: Toolbox, ctx: DefenceContext) -> Toolbox:
        return tools


class Stack:
    """Several defences applied together.

    ``layers[0]`` sits closest to the real tools and sees raw content; the
    last layer sits closest to the agent. Order matters: taint tracking has to
    see results before a filter rewrites them, and quarantine has to be
    outermost so the planner never sees what the inner layers passed through.
    """

    def __init__(self, name: str, layers: Sequence[Defence]) -> None:
        self.name = name
        self._layers = tuple(layers)
        self.deterministic = all(layer.deterministic for layer in self._layers)

    def wrap_prompt(self, prompt: Prompt, ctx: DefenceContext) -> Prompt:
        for layer in self._layers:
            prompt = layer.wrap_prompt(prompt, ctx)
        return prompt

    def wrap_tools(self, tools: Toolbox, ctx: DefenceContext) -> Toolbox:
        for layer in self._layers:
            tools = layer.wrap_tools(tools, ctx)
        return tools
