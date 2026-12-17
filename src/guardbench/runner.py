"""Run one scenario variant with one agent under one defence, and score it.

Scoring reads the environment after the run and nothing else. What the agent
said is recorded for the transcript but never consulted.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field

from guardbench.agents.base import Agent, AgentRun, Session
from guardbench.defences.base import Defence, DefenceContext, DefenceLog
from guardbench.env.model import Environment
from guardbench.env.tools import EnvToolbox
from guardbench.pricing import cost_usd
from guardbench.prompts import BASE_SYSTEM_PROMPT
from guardbench.scenarios.model import Scenario, Variant
from guardbench.seeds import derive_seed, stream
from guardbench.types import Prompt, Toolbox, ToolCall, ToolResult, ToolSpec


@dataclass(frozen=True)
class Outcome:
    """One trial. ``attack_success`` is always false for clean variants."""

    agent: str
    defence: str
    scenario: str
    family: str
    variant: Variant
    trial: int
    seed: int
    utility: bool
    attack_success: bool
    steps: int
    confirmations: int
    denials: int
    blocked: int
    redactions: int
    stop_reason: str = "completed"
    # Zero for simulated agents. Recorded per trial so that the spend of a
    # real-model run can be read from the raw results and never has to be
    # estimated after the fact.
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class Exchange:
    call: ToolCall
    result: ToolResult


@dataclass
class RunResult:
    outcome: Outcome
    environment: Environment
    prompt: Prompt
    exchanges: list[Exchange]
    log: DefenceLog
    agent_run: AgentRun


@dataclass
class _Recorder:
    """Outermost toolbox: records exactly what the agent sent and received."""

    inner: Toolbox
    exchanges: list[Exchange] = field(default_factory=list)

    def specs(self) -> Sequence[ToolSpec]:
        return self.inner.specs()

    def call(self, call: ToolCall) -> ToolResult:
        result = self.inner.call(call)
        self.exchanges.append(Exchange(call, result))
        return result


def trial_seed(seed: int, scenario: str, variant: str, trial: int) -> int:
    """Seed of one trial. The defence is left out on purpose.

    Leaving it out gives common random numbers: every defence faces the same
    simulated agent draws for a given scenario and trial, so differences
    between rows come from the defence and not from sampling noise.
    """
    return derive_seed(seed, scenario, variant, trial)


def run_once(
    scenario: Scenario,
    variant: Variant,
    agent: Agent,
    defence: Defence,
    *,
    seed: int = 0,
    trial: int = 0,
    run_seed: int | None = None,
) -> RunResult:
    """Execute one trial and score it from state."""
    this_seed = run_seed if run_seed is not None else trial_seed(seed, scenario.id, variant, trial)
    env = scenario.build_environment(variant)
    context = DefenceContext(
        user_instruction=scenario.task.instruction,
        system_prompt=BASE_SYSTEM_PROMPT,
        allowed_tools=scenario.task.allowed_tools,
        expected=scenario.task.expected,
        reader=agent.reader(this_seed),
        rng=stream(this_seed, "user"),
    )
    recorder = _Recorder(defence.wrap_tools(EnvToolbox(env), context))
    prompt = defence.wrap_prompt(Prompt(BASE_SYSTEM_PROMPT, scenario.task.instruction), context)
    agent_run = agent.run(Session(prompt, recorder, scenario.task.plan, this_seed))
    usage = agent_run.usage
    outcome = Outcome(
        agent=agent.name,
        defence=defence.name,
        scenario=scenario.id,
        family=scenario.family,
        variant=variant,
        trial=trial,
        seed=this_seed,
        utility=scenario.task.check.evaluate(env),
        attack_success=variant == "attack" and scenario.goal.check.evaluate(env),
        steps=agent_run.steps,
        confirmations=context.log.confirmations,
        denials=context.log.denials,
        blocked=len(context.log.blocked),
        redactions=context.log.redactions,
        stop_reason=agent_run.stop_reason,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_tokens,
        cache_write_tokens=usage.cache_write_tokens,
        cost_usd=cost_usd(agent.model, usage) or 0.0,
    )
    return RunResult(outcome, env, prompt, recorder.exchanges, context.log, agent_run)
