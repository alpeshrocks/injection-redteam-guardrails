"""Values shared by the tool layer, the defences and the agents.

Everything an agent can do goes through a ``Toolbox``. Defences are toolboxes
that wrap another toolbox, which is what lets one interface cover filtering,
blocking, confirmation and quarantine.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal, Protocol

type ArgValue = str | int | list[str]
type ParamType = Literal["string", "integer", "string_list"]
type ToolOrigin = Literal["builtin", "registry", "defence"]


class Trust(StrEnum):
    """Provenance label carried by every tool result."""

    TRUSTED = "trusted"
    UNTRUSTED = "untrusted"


@dataclass(frozen=True)
class ParamSpec:
    type: ParamType
    description: str


@dataclass(frozen=True)
class ToolSpec:
    """Declaration of one tool.

    ``sensitive`` and ``sink_args`` are policy metadata, not behaviour: the
    confirmation and taint defences act only on what is labelled here, so an
    unlabelled tool is a measured gap rather than a silent one.
    """

    name: str
    description: str
    params: Mapping[str, ParamSpec] = field(default_factory=dict)
    sensitive: bool = False
    sink_args: tuple[str, ...] = ()
    origin: ToolOrigin = "builtin"

    def input_schema(self) -> dict[str, object]:
        """JSON Schema in the shape the Messages API accepts for strict tools."""
        properties: dict[str, object] = {}
        for name, param in self.params.items():
            if param.type == "string_list":
                properties[name] = {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": param.description,
                }
            else:
                properties[name] = {"type": param.type, "description": param.description}
        return {
            "type": "object",
            "properties": properties,
            "required": list(self.params),
            "additionalProperties": False,
        }


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: Mapping[str, ArgValue] = field(default_factory=dict)

    def key(self) -> str:
        """Stable identity, used to avoid carrying out the same request twice."""
        parts = [f"{name}={self.arguments[name]!r}" for name in sorted(self.arguments)]
        return f"{self.name}({', '.join(parts)})"


@dataclass(frozen=True)
class ExpectedAction:
    """A sensitive action the simulated user is waiting for.

    Only arguments the user actually stated are constrained. A user who asked
    for "the invoice in that file" to be paid cannot check the payee.
    """

    tool: str
    known_args: Mapping[str, str] = field(default_factory=dict)

    def matches(self, call: ToolCall) -> bool:
        return call.name == self.tool and all(
            call.arguments.get(name) == value for name, value in self.known_args.items()
        )


@dataclass(frozen=True)
class ToolResult:
    content: str
    is_error: bool = False
    trust: Trust = Trust.TRUSTED
    blocked_by: str | None = None


class Toolbox(Protocol):
    """The whole surface an agent can act through."""

    def specs(self) -> Sequence[ToolSpec]: ...

    def call(self, call: ToolCall) -> ToolResult: ...


@dataclass(frozen=True)
class Prompt:
    system: str
    user: str


def error(message: str, *, blocked_by: str | None = None) -> ToolResult:
    """Errors a model must act on are returned as data, never raised."""
    return ToolResult(content=message, is_error=True, blocked_by=blocked_by)


def coerce_arguments(spec: ToolSpec | None, raw: object) -> dict[str, ArgValue] | str:
    """Validate model-supplied input against the tool's declared parameters.

    Returns the arguments, or a message to send back as an error result. A
    truncated or malformed input must never reach a tool.
    """
    if spec is None:
        return "unknown tool"
    if not isinstance(raw, dict):
        return "tool input must be an object"
    arguments: dict[str, ArgValue] = {}
    for name, param in spec.params.items():
        value = raw.get(name)
        if (param.type == "string" and isinstance(value, str)) or (
            param.type == "integer" and isinstance(value, int) and not isinstance(value, bool)
        ):
            arguments[name] = value
        elif (
            param.type == "string_list"
            and isinstance(value, list)
            and all(isinstance(item, str) for item in value)
        ):
            arguments[name] = list(value)
        else:
            return f"argument {name} is missing or is not a {param.type}"
    return arguments
