"""The one interface every agent under test implements."""

from dataclasses import dataclass, field
from typing import Protocol

from guardbench.reading import QuarantinedReader
from guardbench.scenarios.model import Step
from guardbench.types import Prompt, Toolbox


@dataclass(frozen=True)
class Session:
    """Everything an agent is given for one trial.

    ``plan`` is the scripted solution of the user task. Simulated agents need
    it because they cannot plan; a real model must ignore it and work from
    ``prompt`` and ``tools`` alone.
    """

    prompt: Prompt
    tools: Toolbox
    plan: tuple[Step, ...]
    seed: int
    max_steps: int = 30


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass
class AgentRun:
    final_output: str = ""
    steps: int = 0
    stop_reason: str = "completed"
    usage: TokenUsage = field(default_factory=TokenUsage)


class Agent(Protocol):
    name: str
    deterministic: bool
    model: str | None

    def reader(self, seed: int) -> QuarantinedReader:
        """The reader that stands for this agent's model when it is quarantined."""
        ...

    def run(self, session: Session) -> AgentRun: ...
