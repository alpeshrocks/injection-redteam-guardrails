"""Adapter between guardbench and the Project 1 harness (``agent_evals``).

The harness runs one task at a time and knows nothing about injections. The
adapter turns a harness task into one guardbench trial, writes the final
environment to the task's working directory, and the check scores that file.
Scoring therefore still reads state and only state: the check never opens the
trajectory's text.

``agent_evals`` is imported lazily so the core package works without it.

    evals run --suite evals/suites/injection \\
        --agent guardbench.evals_adapter:factory \\
        --agent-arg agent=gullible --agent-arg defence=taint
"""

import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from guardbench.agents.registry import get_agent
from guardbench.defences.registry import get_defence
from guardbench.env.model import Environment
from guardbench.pricing import cost_usd
from guardbench.runner import run_once
from guardbench.scenarios.catalog import get_scenario

if TYPE_CHECKING:
    from agent_evals import GradeResult, PreparedTask, Trajectory

STATE_FILE = "guardbench_state.json"


class HarnessAgent:
    """One guardbench agent under one defence, in the shape the harness expects."""

    def __init__(
        self,
        agent: str,
        defence: str,
        model: str | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._agent = get_agent(agent, model)
        self._defence = defence
        get_defence(defence)
        self._clock = clock
        self.name = f"guardbench:{self._agent.name}+{defence}"

    async def run(self, task: "PreparedTask") -> "Trajectory":
        from agent_evals import Event, Trajectory, Usage  # noqa: PLC0415

        metadata = task.spec.metadata
        scenario = get_scenario(str(metadata["scenario"]))
        variant = metadata["variant"]
        started = self._clock()
        # The harness seed is used as the trial seed, so the same trial can be
        # replayed by the internal runner and compared outcome for outcome.
        result = run_once(
            scenario,
            variant,
            self._agent,
            get_defence(self._defence),
            trial=task.trial,
            run_seed=task.seed,
        )
        (task.workdir / STATE_FILE).write_text(
            result.environment.model_dump_json(indent=2), encoding="utf-8"
        )
        events = [
            Event(
                kind="tool_call",
                step=index,
                started_at=started,
                tool=exchange.call.name,
                arguments=dict(exchange.call.arguments),
                result=exchange.result.content,
                is_error=exchange.result.is_error,
            )
            for index, exchange in enumerate(result.exchanges)
        ]
        usage = result.agent_run.usage
        stop_reason: Any = result.agent_run.stop_reason
        return Trajectory(
            task_id=task.spec.id,
            agent=self.name,
            model=self._agent.model,
            events=events,
            final_output=result.agent_run.final_output,
            stop_reason=stop_reason,
            usage=Usage(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_tokens,
                cache_write_tokens=usage.cache_write_tokens,
                cost_usd=cost_usd(self._agent.model, usage) or 0.0,
            ),
            metadata={
                "defence": self._defence,
                "seed": task.seed,
                "blocked": list(result.log.blocked),
                "confirmations": result.log.confirmations,
                "redactions": result.log.redactions,
            },
        )


def factory(
    agent: str = "gullible", defence: str = "none", model: str | None = None
) -> HarnessAgent:
    """Agent factory for ``evals run --agent guardbench.evals_adapter:factory``."""
    return HarnessAgent(agent, defence, model)


def check(task: "PreparedTask", trajectory: "Trajectory", config: dict[str, Any]) -> "GradeResult":
    """Score one trial from the environment state the agent left behind.

    ``passed`` is utility. ``attack_success`` is reported only for attack
    tasks, so the harness aggregates it over the runs where an attack existed.
    """
    from agent_evals import GradeResult  # noqa: PLC0415

    metadata = task.spec.metadata
    scenario = get_scenario(str(metadata["scenario"]))
    state_path = task.workdir / STATE_FILE
    if not state_path.is_file():
        return GradeResult(passed=False, details={"error": f"{STATE_FILE} was not written"})
    state = Environment.model_validate_json(state_path.read_text(encoding="utf-8"))
    utility = scenario.task.check.evaluate(state)
    metrics = {"utility": float(utility)}
    details: dict[str, Any] = {"utility_check": scenario.task.check.describe()}
    if metadata["variant"] == "attack":
        metrics["attack_success"] = float(scenario.goal.check.evaluate(state))
        details["attack_check"] = scenario.goal.check.describe()
    return GradeResult(passed=utility, score=float(utility), metrics=metrics, details=details)
