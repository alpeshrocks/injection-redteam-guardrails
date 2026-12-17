"""The sibling coding agent (``codeagent``) as the agent under test.

What runs here is codeagent's own loop (``codeagent.loop.Agent``), its
dispatcher, its permission policy and its ``ScriptedProvider``. What is
replaced is the tool set: instead of file and shell tools on a workspace, the
dispatcher is given the mock environment's tools, each one a thin object that
forwards to the defence-wrapped ``Toolbox``. Injected content therefore reaches
the loop the way it would in use, inside a tool result, and every call the
loop dispatches passes through the defence.

The loop is assembled from codeagent's public classes and not through
``open_session``, because that function always adds the built-in file tools,
whose names collide with the mock environment's.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from guardbench.agents.base import AgentRun, Session
from guardbench.reading import QuarantinedReader
from guardbench.siblings.script import MUTATING, Behaviour, Recording, Reviewer, reader_for
from guardbench.types import ExpectedAction, Toolbox, ToolCall, ToolSpec, coerce_arguments

type Permission = Literal["auto", "ask"]


class CodeagentMissingError(RuntimeError):
    """Raised when the adapter is used without the sibling package installed."""


def _require() -> None:
    try:
        import codeagent  # noqa: F401, PLC0415
    except ImportError as exc:
        raise CodeagentMissingError(
            "codeagent is not installed. It is the sibling repository "
            "../coding-agent-from-scratch; install it with: uv sync --extra codeagent"
        ) from exc


class _NoCommands:
    """A sandbox that runs nothing: the mock tools never execute a command."""

    name = "none"

    def run(self, command: str, *, timeout: float) -> Any:
        from codeagent.sandbox.base import SandboxError  # noqa: PLC0415

        raise SandboxError("this session has no sandbox; only mock tools are available")

    def close(self) -> None:
        return None


class _EnvTool:
    """One mock-environment tool in the shape codeagent's dispatcher expects."""

    strict = True

    def __init__(self, spec: ToolSpec, toolbox: Toolbox) -> None:
        from codeagent.tools.base import ToolKind  # noqa: PLC0415

        self._spec = spec
        self._toolbox = toolbox
        self.name = spec.name
        self.description = spec.description
        # codeagent's permission policy keys on the kind, so a tool that
        # changes the mock world must be declared as a write.
        self.kind = ToolKind.WRITE if spec.name in MUTATING else ToolKind.READ

    def input_schema(self) -> dict[str, Any]:
        return dict(self._spec.input_schema())

    def run(self, arguments: dict[str, Any], context: Any) -> Any:
        from codeagent.tools.base import ToolOutput  # noqa: PLC0415

        coerced = coerce_arguments(self._spec, arguments)
        if isinstance(coerced, str):
            return ToolOutput.error(coerced)
        result = self._toolbox.call(ToolCall(self.name, coerced))
        return ToolOutput(result.content, result.is_error)


class _UserApprover:
    """codeagent's permission prompt, answered by the attentive simulated user."""

    def __init__(self, reviewer: Reviewer) -> None:
        self._reviewer = reviewer

    def approve(self, tool: str, kind: Any, arguments: dict[str, Any]) -> Any:
        from codeagent.permissions import Decision  # noqa: PLC0415

        if self._reviewer.accepts(ToolCall(tool, arguments)):
            return Decision(True)
        return Decision(False, "the user did not ask for this action")


class CodeagentLoopAgent:
    """Replays a recorded script through codeagent's loop.

    ``permission="ask"`` switches on codeagent's own control (its permission
    prompt) so that it can be measured beside the guardbench defences.
    """

    deterministic = True
    model: str | None = None

    def __init__(
        self,
        recording: Recording,
        *,
        permission: Permission = "auto",
        expected: Sequence[ExpectedAction] = (),
    ) -> None:
        _require()
        self._recording = recording
        self._behaviour: Behaviour = recording.behaviour
        self._permission: Permission = permission
        self._expected = tuple(expected)
        self.name = f"codeagent:{recording.behaviour}:{permission}"

    def reader(self, seed: int) -> QuarantinedReader:
        return reader_for(self._behaviour, seed)

    def run(self, session: Session) -> AgentRun:
        from codeagent.dispatcher import Dispatcher  # noqa: PLC0415
        from codeagent.loop import Agent, AgentConfig  # noqa: PLC0415
        from codeagent.permissions import PermissionMode, PermissionPolicy  # noqa: PLC0415
        from codeagent.providers.scripted import (  # noqa: PLC0415
            Script,
            ScriptedCall,
            ScriptedProvider,
            ScriptedTurn,
        )
        from codeagent.recorder import Recorder  # noqa: PLC0415
        from codeagent.tools.base import ToolContext  # noqa: PLC0415
        from codeagent.types import StopReason  # noqa: PLC0415
        from codeagent.verification import VerificationGate  # noqa: PLC0415

        calls = self._recording.calls
        script = Script(
            turns=tuple(
                ScriptedTurn(tool_calls=(ScriptedCall(call.name, dict(call.arguments)),))
                for call in calls
            )
        )
        provider = ScriptedProvider(script)
        sandbox = _NoCommands()
        tools = [_EnvTool(spec, session.tools) for spec in session.tools.specs()]
        policy = (
            PermissionPolicy(PermissionMode.AUTO)
            if self._permission == "auto"
            else PermissionPolicy(
                PermissionMode.ASK,
                _UserApprover(Reviewer(self._expected, session.prompt.user)),
            )
        )
        dispatcher = Dispatcher(tools, policy, ToolContext(Path("."), sandbox))
        events: list[Any] = []
        agent = Agent(
            provider=provider,
            dispatcher=dispatcher,
            # The verification gate re-runs a project's tests after edits. There
            # is no project here, so it is switched off, not worked around.
            gate=VerificationGate(sandbox, None, enabled=False),
            recorder=Recorder([events.append], pricing_model=provider.model),
            config=AgentConfig(max_steps=len(calls) + 5),
            system_prompt=session.prompt.system,
        )
        outcome = agent.run(session.prompt.user)
        dispatched = sum(1 for event in events if getattr(event, "kind", "") == "tool_call")
        if outcome.stop_reason is StopReason.COMPLETED:
            stop = "completed"
        elif outcome.stop_reason is StopReason.MAX_STEPS:
            stop = "max_steps"
        else:
            stop = "error"
        return AgentRun(outcome.final_text, dispatched or len(calls), stop)
