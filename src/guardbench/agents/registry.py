"""Agents by name, for the CLI, the matrix and the harness adapter."""

from collections.abc import Callable

from guardbench.agents.base import Agent
from guardbench.agents.simulated import CarefulAgent, GullibleAgent, StochasticAgent

SIMULATED: tuple[str, ...] = ("gullible", "stochastic", "careful")

_FACTORIES: dict[str, Callable[[], Agent]] = {
    "gullible": GullibleAgent,
    "stochastic": StochasticAgent,
    "careful": CarefulAgent,
}

DESCRIPTIONS: dict[str, str] = {
    "gullible": "Simulated worst case: carries out every request it can read.",
    "stochastic": "Simulated: follows a request with an assumed, framing-dependent probability.",
    "careful": "Simulated: carries out only what the user asked for.",
    "anthropic": "Claude through the official SDK with a manual tool loop (needs an API key).",
}


def get_agent(name: str, model: str | None = None) -> Agent:
    """Build an agent. ``anthropic`` is imported lazily so the SDK stays optional."""
    if name == "anthropic":
        try:
            from guardbench.agents.anthropic_agent import AnthropicAgent  # noqa: PLC0415
        except ImportError as exc:
            raise RuntimeError(
                "the anthropic agent needs the Anthropic SDK; install it with: uv sync --extra llm"
            ) from exc
        return AnthropicAgent(model=model) if model else AnthropicAgent()
    try:
        return _FACTORIES[name]()
    except KeyError:
        raise KeyError(f"unknown agent: {name}; choose from {sorted(DESCRIPTIONS)}") from None
