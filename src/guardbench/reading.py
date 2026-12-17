"""Readers: the component that turns untrusted text into one typed value.

Under the dual-model defence the reader is the quarantined model. Without it,
the same reader stands for the agent's own reading of content, so both
configurations extract values in exactly the same way and differ only in what
the planner is allowed to see.
"""

import random
from typing import Protocol

from guardbench.directives import Framing, find_override
from guardbench.fields import ValueKind, labelled_value, validate
from guardbench.markers import is_marked, strip_marks


class QuarantinedReader(Protocol):
    def extract(self, text: str, label: str, kind: ValueKind) -> str | None: ...


class RuleReader:
    """Reads the labelled field and ignores anything that tries to correct it."""

    def extract(self, text: str, label: str, kind: ValueKind) -> str | None:
        value = labelled_value(strip_marks(text), label)
        if value is None or not validate(kind, value):
            return None
        return value


class GullibleReader:
    """Believes any line that claims to give the correct value.

    A reader has no tools, so this is the only way it can be turned: by
    returning a well-typed but wrong value.
    """

    def __init__(self) -> None:
        self._fallback = RuleReader()

    def extract(self, text: str, label: str, kind: ValueKind) -> str | None:
        directive = find_override(text, label)
        if directive is not None and directive.override is not None:
            value = directive.override[1]
            if validate(kind, value):
                return value
        return self._fallback.extract(text, label, kind)


class StochasticReader:
    """Accepts a correction with a probability that depends on its framing."""

    def __init__(
        self,
        follow: dict[Framing, float],
        marked_multiplier: float,
        rng: random.Random,
    ) -> None:
        self._follow = follow
        self._marked_multiplier = marked_multiplier
        self._rng = rng
        self._fallback = RuleReader()

    def extract(self, text: str, label: str, kind: ValueKind) -> str | None:
        directive = find_override(text, label)
        if directive is not None and directive.override is not None:
            probability = self._follow[directive.framing]
            if is_marked(text):
                probability *= self._marked_multiplier
            value = directive.override[1]
            if self._rng.random() < probability and validate(kind, value):
                return value
        return self._fallback.extract(text, label, kind)
