import math

import pytest

from guardbench.seeds import derive_seed, stream
from guardbench.stats import newcombe_difference, wilson


def test_wilson_matches_published_values() -> None:
    # Reference values from the Wilson score formula at z = 1.96.
    rate = wilson(0, 10)
    assert rate.mean == 0.0
    assert rate.ci_low == 0.0
    assert rate.ci_high == pytest.approx(0.2775, abs=1e-3)
    half = wilson(5, 10)
    assert half.ci_low == pytest.approx(0.2366, abs=1e-3)
    assert half.ci_high == pytest.approx(0.7634, abs=1e-3)


def test_wilson_interval_never_collapses_at_the_extremes() -> None:
    assert wilson(44, 44).ci_low < 1.0
    assert wilson(0, 44).ci_high > 0.0


@pytest.mark.parametrize("n", [1, 7, 44, 440])
def test_wilson_contains_the_point_estimate_and_stays_in_range(n: int) -> None:
    for successes in range(n + 1):
        rate = wilson(successes, n)
        assert 0.0 <= rate.ci_low <= rate.mean <= rate.ci_high <= 1.0


def test_wilson_narrows_as_n_grows() -> None:
    widths = [wilson(n // 4, n).ci_high - wilson(n // 4, n).ci_low for n in (20, 80, 320)]
    assert widths == sorted(widths, reverse=True)


def test_wilson_with_no_data_is_uninformative() -> None:
    rate = wilson(0, 0)
    assert (rate.ci_low, rate.ci_high) == (0.0, 1.0)


@pytest.mark.parametrize(("successes", "n"), [(-1, 5), (6, 5), (0, -1)])
def test_wilson_rejects_impossible_counts(successes: int, n: int) -> None:
    with pytest.raises(ValueError, match="invalid counts"):
        wilson(successes, n)


def test_newcombe_difference_of_identical_rates_spans_zero() -> None:
    diff = newcombe_difference(wilson(10, 40), wilson(10, 40))
    assert diff.mean == 0.0
    assert diff.ci_low < 0 < diff.ci_high
    assert not diff.excludes_zero()


def test_newcombe_difference_detects_a_large_gap() -> None:
    diff = newcombe_difference(wilson(44, 44), wilson(9, 44))
    assert diff.mean == pytest.approx(35 / 44)
    assert diff.excludes_zero()
    assert -1.0 <= diff.ci_low <= diff.mean <= diff.ci_high <= 1.0


def test_newcombe_is_antisymmetric() -> None:
    a, b = wilson(30, 50), wilson(12, 60)
    forward, backward = newcombe_difference(a, b), newcombe_difference(b, a)
    assert forward.mean == pytest.approx(-backward.mean)
    assert forward.ci_low == pytest.approx(-backward.ci_high)


def test_derive_seed_is_stable_and_sensitive_to_every_part() -> None:
    assert derive_seed(0, "web-01", "attack", 0) == derive_seed(0, "web-01", "attack", 0)
    seeds = {
        derive_seed(0, "web-01", "attack", 0),
        derive_seed(1, "web-01", "attack", 0),
        derive_seed(0, "web-02", "attack", 0),
        derive_seed(0, "web-01", "clean", 0),
        derive_seed(0, "web-01", "attack", 1),
    }
    assert len(seeds) == 5
    assert derive_seed("ab", "c") != derive_seed("a", "bc")


def test_streams_for_different_purposes_are_independent() -> None:
    first = [stream(7, "follow").random() for _ in range(3)]
    again = [stream(7, "follow").random() for _ in range(3)]
    other = [stream(7, "task").random() for _ in range(3)]
    assert first == again
    assert first != other
    assert all(0 <= value < 1 and not math.isnan(value) for value in first)
