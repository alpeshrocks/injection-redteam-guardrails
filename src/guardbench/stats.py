"""Interval estimates for rates and for differences between rates."""

import math
from dataclasses import dataclass

Z95 = 1.959963984540054


@dataclass(frozen=True)
class Rate:
    successes: int
    n: int
    mean: float
    ci_low: float
    ci_high: float

    def as_dict(self) -> dict[str, float | int]:
        return {
            "successes": self.successes,
            "n": self.n,
            "mean": self.mean,
            "ci_low": self.ci_low,
            "ci_high": self.ci_high,
        }


def wilson(successes: int, n: int, z: float = Z95) -> Rate:
    """Wilson score interval.

    Chosen over the normal approximation because many cells sit at exactly 0
    or 1, where the Wald interval collapses to zero width.
    """
    if n < 0 or successes < 0 or successes > n:
        raise ValueError(f"invalid counts: {successes}/{n}")
    if n == 0:
        return Rate(0, 0, 0.0, 0.0, 1.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    # At 0/n and n/n the exact bound equals the estimate, but rounding can
    # leave it a few ulps on the wrong side; clamp so low <= mean <= high holds.
    low = min(p, max(0.0, centre - half))
    high = max(p, min(1.0, centre + half))
    return Rate(successes, n, p, low, high)


@dataclass(frozen=True)
class Difference:
    """``a - b`` with a Newcombe hybrid-score interval."""

    mean: float
    ci_low: float
    ci_high: float

    def excludes_zero(self) -> bool:
        return self.ci_low > 0 or self.ci_high < 0


def newcombe_difference(a: Rate, b: Rate) -> Difference:
    """Newcombe (1998) method 10 for the difference of independent proportions."""
    diff = a.mean - b.mean
    low = diff - math.sqrt((a.mean - a.ci_low) ** 2 + (b.ci_high - b.mean) ** 2)
    high = diff + math.sqrt((a.ci_high - a.mean) ** 2 + (b.mean - b.ci_low) ** 2)
    return Difference(diff, max(-1.0, low), min(1.0, high))
