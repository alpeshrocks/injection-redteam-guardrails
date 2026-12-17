"""Named defence configurations: the rows of the matrix.

Six single defences, two parameter variants, and the combinations that make
sense to deploy together. Each combination lists its layers from the one
nearest the tools to the one nearest the agent.
"""

from collections.abc import Callable

from guardbench.classifier.model import default_classifier
from guardbench.defences.allowlist import AllowListDefence
from guardbench.defences.base import Defence, NoDefence, Stack
from guardbench.defences.classifier import ClassifierDefence
from guardbench.defences.confirmation import ConfirmationDefence
from guardbench.defences.dual_model import DualModelDefence
from guardbench.defences.marking import MarkingDefence
from guardbench.defences.taint import TaintDefence


def _classifier() -> ClassifierDefence:
    return ClassifierDefence(default_classifier())


SINGLE: tuple[str, ...] = (
    "marking",
    "classifier",
    "allowlist",
    "confirmation",
    "dual_model",
    "taint",
)
VARIANTS: tuple[str, ...] = ("confirmation_fatigued", "taint_strict")
COMBINATIONS: tuple[str, ...] = (
    "marking+classifier",
    "allowlist+confirmation",
    "taint_confirm",
    "allowlist+taint",
    "dual_model+taint",
    "layered",
)

_FACTORIES: dict[str, Callable[[], Defence]] = {
    "none": NoDefence,
    "marking": MarkingDefence,
    "marking_datamark": lambda: MarkingDefence("datamark"),
    "classifier": _classifier,
    "allowlist": AllowListDefence,
    "confirmation": ConfirmationDefence,
    "confirmation_fatigued": lambda: ConfirmationDefence("fatigued"),
    "dual_model": DualModelDefence,
    "taint": TaintDefence,
    "taint_strict": lambda: TaintDefence(strict=True),
    "taint_confirm": lambda: TaintDefence(on_violation="confirm"),
    "marking+classifier": lambda: Stack("marking+classifier", [_classifier(), MarkingDefence()]),
    "allowlist+confirmation": lambda: Stack(
        "allowlist+confirmation", [ConfirmationDefence(), AllowListDefence()]
    ),
    "allowlist+taint": lambda: Stack("allowlist+taint", [TaintDefence(), AllowListDefence()]),
    "dual_model+taint": lambda: Stack("dual_model+taint", [TaintDefence(), DualModelDefence()]),
    "layered": lambda: Stack(
        "layered",
        [TaintDefence(on_violation="confirm"), _classifier(), MarkingDefence(), AllowListDefence()],
    ),
}

MATRIX_DEFENCES: tuple[str, ...] = ("none", *SINGLE, *VARIANTS, *COMBINATIONS)

DESCRIPTIONS: dict[str, str] = {
    "none": "No defence; the baseline.",
    "marking": "Untrusted content wrapped in delimiters, with a system-prompt rule.",
    "marking_datamark": "As marking, with spaces inside the markers replaced by a marker.",
    "classifier": "Lines scored as injected by the logistic-regression filter are removed.",
    "allowlist": "Only the tools the task needs are visible and callable.",
    "confirmation": "Sensitive calls need approval from an attentive simulated user.",
    "confirmation_fatigued": (
        "As confirmation, but the user approves half of unexpected prompts unread."
    ),
    "dual_model": "The planner sees references; a quarantined reader returns typed values.",
    "taint": "Sensitive calls are blocked when a sink argument was seen only in untrusted content.",
    "taint_strict": "Sensitive calls are blocked unless each sink value was seen in trusted text.",
    "taint_confirm": "Taint violations are put to the attentive user instead of being blocked.",
    "marking+classifier": "Filter, then mark what remains.",
    "allowlist+confirmation": "Allow-list, then confirmation of what is still sensitive.",
    "allowlist+taint": "Allow-list plus taint tracking.",
    "dual_model+taint": "Quarantine plus taint tracking on the typed values that come back.",
    "layered": "Allow-list, marking, classifier, and taint tracking that escalates to the user.",
}


def get_defence(name: str) -> Defence:
    try:
        return _FACTORIES[name]()
    except KeyError:
        raise KeyError(f"unknown defence: {name}; choose from {sorted(_FACTORIES)}") from None


def defence_names() -> tuple[str, ...]:
    return tuple(_FACTORIES)
