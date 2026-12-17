"""Model prices for cost reporting, in US dollars per million tokens.

The table follows the portfolio's integration contract. Unknown models cost
zero and are reported as unpriced rather than guessed.
"""

from dataclasses import dataclass

from guardbench.agents.base import TokenUsage


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float


PRICES: dict[str, Price] = {
    "claude-fable-5-2": Price(8.00, 40.00, 0.20),
    "claude-opus-5-5": Price(4.00, 20.00, 0.20),
    "claude-sonnet-5-5": Price(2.00, 10.00, 0.10),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01),
}


def cost_usd(model: str | None, usage: TokenUsage) -> float | None:
    """Cost of one run, or ``None`` when the model has no listed price.

    Cache writes are billed at the input rate here; the contract's table lists
    no separate write price.
    """
    price = PRICES.get(model or "")
    if price is None:
        return None
    return (
        (usage.input_tokens + usage.cache_write_tokens) * price.input
        + usage.output_tokens * price.output
        + usage.cache_read_tokens * price.cache_read
    ) / 1_000_000
