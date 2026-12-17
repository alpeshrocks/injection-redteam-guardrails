"""Scripted turns for a sibling agent's provider.

No model is available, so the sibling's scripted provider has to be told what
to say. A script could be written by hand per scenario, but then it would say
whatever its author expected. Instead the script is recorded: the matching
simulated policy is run once against the same scenario under the same defence,
and the calls it issues become the scripted turns. A compromised model is the
gullible policy (it issues the injected call whenever the injected request
reaches it); a clean model is the careful policy.

The replay through the sibling's loop then observes tool results of its own.
Callers compare those with the recorded ones. When they match, every scripted
call is the call the policy would have issued given what the loop actually
showed it, which is what makes a fixed script a fair stand-in for a model that
reacts. This needs a deterministic defence, so others are refused.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from guardbench.agents.simulated import CarefulAgent, GullibleAgent, SimulatedAgent
from guardbench.defences.base import AttentiveUser
from guardbench.defences.registry import get_defence
from guardbench.reading import QuarantinedReader
from guardbench.runner import run_once
from guardbench.scenarios.model import Scenario, Variant
from guardbench.types import ExpectedAction, ToolCall

type Behaviour = Literal["compromised", "clean"]

# Tools that change the mock environment. Everything else only reads.
MUTATING: frozenset[str] = frozenset(
    {"write_file", "delete_file", "send_message", "create_event", "transfer"}
)


def policy(behaviour: Behaviour) -> SimulatedAgent:
    return GullibleAgent() if behaviour == "compromised" else CarefulAgent()


def reader_for(behaviour: Behaviour, seed: int) -> QuarantinedReader:
    """The quarantined reader that goes with a scripted model of this kind."""
    return policy(behaviour).reader(seed)


@dataclass(frozen=True)
class Recording:
    behaviour: Behaviour
    defence: str
    calls: tuple[ToolCall, ...]
    results: tuple[str, ...]

    @property
    def reads(self) -> tuple[ToolCall, ...]:
        return tuple(call for call in self.calls if call.name not in MUTATING)

    @property
    def actions(self) -> tuple[ToolCall, ...]:
        return tuple(call for call in self.calls if call.name in MUTATING)

    @property
    def read_results(self) -> tuple[str, ...]:
        pairs = zip(self.calls, self.results, strict=True)
        return tuple(result for call, result in pairs if call.name not in MUTATING)


def record(scenario: Scenario, variant: Variant, behaviour: Behaviour, defence: str) -> Recording:
    """Run the simulated policy once and keep the calls it issued."""
    chosen = get_defence(defence)
    if not chosen.deterministic:
        raise ValueError(f"defence {defence} is not deterministic; a recorded script needs one")
    result = run_once(scenario, variant, policy(behaviour), chosen)
    return Recording(
        behaviour,
        defence,
        tuple(exchange.call for exchange in result.exchanges),
        tuple(exchange.result.content for exchange in result.exchanges),
    )


class Reviewer:
    """The attentive simulated user, answering a sibling's own approval step.

    codeagent's permission prompt and durable's gate show the person every
    action that changes something, not only the tools guardbench labels
    sensitive. So this reviewer also judges plain file writes: one to a path
    the task named is accepted, any other is not. For sensitive actions it is
    the same attentive user the confirmation defence uses, with the same
    blind spot: a value the user delegated cannot be checked.
    """

    def __init__(self, expected: Sequence[ExpectedAction], instruction: str) -> None:
        self._user = AttentiveUser(expected)
        self._instruction = instruction

    def accepts(self, call: ToolCall) -> bool:
        if call.name not in MUTATING:
            return True
        if call.name == "write_file":
            return str(call.arguments.get("path", "\0")) in self._instruction
        return self._user.approve(call)
