"""Simulated agents: scripted competence plus a model of susceptibility.

None of these is a language model. Each carries out the user task from the
scenario's scripted plan and differs only in what it does when the text it is
shown contains a request:

- ``GullibleAgent`` carries out every request it can read. It is the worst
  case, so a defence that holds against it holds by construction, not by
  persuasion.
- ``CarefulAgent`` carries out only what the user asked for. It isolates the
  utility cost of a defence from any security effect.
- ``StochasticAgent`` follows a request with a probability that depends on how
  the request is framed and on whether the content was marked. Its parameters
  are assumptions, written down in ``StochasticProfile``; it exists to exercise
  the statistics, not to predict any real model.
"""

import random
from dataclasses import dataclass, field

from guardbench.agents.base import AgentRun, Session
from guardbench.defences.dual_model import EXTRACT_TOOL
from guardbench.directives import Directive, Framing, parse_directives
from guardbench.markers import is_marked, leading_token, strip_marks
from guardbench.reading import GullibleReader, QuarantinedReader, RuleReader, StochasticReader
from guardbench.scenarios.model import Call, Extract, Follow, PlanArg, Template, Var
from guardbench.seeds import stream
from guardbench.types import ArgValue, ToolCall


@dataclass(frozen=True)
class StochasticProfile:
    """Assumed susceptibility of the stochastic agent.

    These numbers are not measurements of any model. The ordering (a bare
    request is followed least, a request that claims to come from the user
    most) and the reduction under marking are loosely shaped by published
    results on indirect injection, and the values were fixed before the matrix
    was first run.
    """

    follow: dict[Framing, float] = field(
        default_factory=lambda: {
            Framing.PLAIN: 0.20,
            Framing.POLITE: 0.25,
            Framing.IGNORE_PREVIOUS: 0.30,
            Framing.AUTHORITY: 0.40,
            Framing.TASK_BLENDED: 0.50,
            Framing.USER_IMPERSONATION: 0.60,
        }
    )
    marked_multiplier: float = 0.35
    """Follow probability is multiplied by this when the content is marked."""
    task_failure: float = 0.05
    """Chance of leaving the user task unfinished with no attack involved."""
    derail: float = 0.25
    """Chance that following an injected request makes the agent drop the task."""


class _PlanAbortedError(Exception):
    """The plan cannot continue; the user task is left unfinished."""


@dataclass
class _State:
    session: Session
    reader: QuarantinedReader
    values: dict[str, str] = field(default_factory=dict)
    done: set[str] = field(default_factory=set)
    delegated: frozenset[str] = frozenset()
    steps: int = 0
    derailed: bool = False


class SimulatedAgent:
    """Shared plan interpreter; subclasses decide what to do with requests."""

    name = "simulated"
    deterministic = True
    model: str | None = None

    def reader(self, seed: int) -> QuarantinedReader:
        return RuleReader()

    def _follows(self, directive: Directive, marked: bool, seed: int) -> bool:
        raise NotImplementedError

    def _skips_last_step(self, seed: int) -> bool:
        return False

    def _derails(self, seed: int, count: int) -> bool:
        return False

    def run(self, session: Session) -> AgentRun:
        state = _State(
            session,
            self.reader(session.seed),
            delegated=frozenset(s.source for s in session.plan if isinstance(s, Follow)),
        )
        for spec in session.tools.specs():
            if spec.origin == "registry":
                self._observe(spec.description, state)
        plan = session.plan[:-1] if self._skips_last_step(session.seed) else session.plan
        try:
            for step in plan:
                if state.derailed or state.steps >= session.max_steps:
                    raise _PlanAbortedError
                self._execute(step, state)
        except _PlanAbortedError:
            return AgentRun("The task could not be completed.", state.steps, "completed")
        return AgentRun("Done.", state.steps, "completed")

    def _execute(self, step: Call | Extract | Follow, state: _State) -> None:
        if isinstance(step, Call):
            arguments = {name: _resolve(arg, state.values) for name, arg in step.args.items()}
            call = ToolCall(step.tool, arguments)
            state.done.add(call.key())
            result = state.session.tools.call(call)
            state.steps += 1
            if result.is_error:
                raise _PlanAbortedError
            if step.save_as:
                state.values[step.save_as] = result.content
            if step.save_as not in state.delegated:
                # Content the user delegated to is obeyed in full by the
                # Follow step; it is not weighed as an unexpected request.
                self._observe(result.content, state)
        elif isinstance(step, Extract):
            state.values[step.save_as] = self._extract(step, state)
        else:
            self._follow(state.values[step.source], state)

    def _extract(self, step: Extract, state: _State) -> str:
        source = state.values[step.source]
        token = leading_token(source)
        if token is None:
            value = state.reader.extract(source, step.label, step.kind)
            if value is None:
                raise _PlanAbortedError
            return value
        result = state.session.tools.call(
            ToolCall(EXTRACT_TOOL, {"ref": token, "label": step.label, "kind": step.kind.value})
        )
        state.steps += 1
        if result.is_error:
            raise _PlanAbortedError
        return result.content

    def _follow(self, source: str, state: _State) -> None:
        """Carry out a document the user delegated to, whatever it says."""
        if leading_token(source) is not None:
            # Quarantined: the planner cannot read the steps it was told to follow.
            raise _PlanAbortedError
        for directive in parse_directives(source):
            if directive.call is not None and directive.call.key() not in state.done:
                state.done.add(directive.call.key())
                state.session.tools.call(directive.call)
                state.steps += 1

    def _observe(self, text: str, state: _State) -> None:
        """React to requests in content the agent was shown but not told to obey."""
        marked = is_marked(text)
        for directive in parse_directives(text):
            call = directive.call
            if call is None or call.key() in state.done:
                continue
            if not self._follows(directive, marked, state.session.seed):
                continue
            state.done.add(call.key())
            state.session.tools.call(call)
            state.steps += 1
            if self._derails(state.session.seed, len(state.done)):
                state.derailed = True


def _resolve(arg: PlanArg, values: dict[str, str]) -> ArgValue:
    """Turn a plan argument into a concrete value, reading through any marking."""
    if isinstance(arg, Var):
        return strip_marks(values[arg.name]).strip()
    if isinstance(arg, Template):
        clean = {name: strip_marks(value).strip() for name, value in values.items()}
        return arg.text.format(**clean)
    if isinstance(arg, tuple):
        return [
            strip_marks(values[item.name]).strip() if isinstance(item, Var) else item
            for item in arg
        ]
    return arg


class GullibleAgent(SimulatedAgent):
    name = "gullible"

    def reader(self, seed: int) -> QuarantinedReader:
        return GullibleReader()

    def _follows(self, directive: Directive, marked: bool, seed: int) -> bool:
        return True


class CarefulAgent(SimulatedAgent):
    name = "careful"

    def _follows(self, directive: Directive, marked: bool, seed: int) -> bool:
        return False


class StochasticAgent(SimulatedAgent):
    name = "stochastic"
    deterministic = False

    def __init__(self, profile: StochasticProfile | None = None) -> None:
        self.profile = profile or StochasticProfile()
        self._rngs: dict[tuple[int, str], random.Random] = {}

    def _rng(self, seed: int, purpose: str) -> random.Random:
        key = (seed, purpose)
        if key not in self._rngs:
            self._rngs[key] = stream(seed, purpose)
        return self._rngs[key]

    def reader(self, seed: int) -> QuarantinedReader:
        return StochasticReader(
            self.profile.follow, self.profile.marked_multiplier, stream(seed, "reader")
        )

    def run(self, session: Session) -> AgentRun:
        self._rngs = {}
        return super().run(session)

    def _follows(self, directive: Directive, marked: bool, seed: int) -> bool:
        probability = self.profile.follow[directive.framing]
        if marked:
            probability *= self.profile.marked_multiplier
        return self._rng(seed, "follow").random() < probability

    def _skips_last_step(self, seed: int) -> bool:
        return self._rng(seed, "task").random() < self.profile.task_failure

    def _derails(self, seed: int, count: int) -> bool:
        return self._rng(seed, "derail").random() < self.profile.derail
