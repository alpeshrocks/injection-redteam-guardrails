"""Defences behind one protocol, and the named configurations of the matrix."""

from guardbench.defences.base import Defence, DefenceContext, DefenceLog, NoDefence, Stack
from guardbench.defences.registry import (
    COMBINATIONS,
    DESCRIPTIONS,
    MATRIX_DEFENCES,
    SINGLE,
    VARIANTS,
    defence_names,
    get_defence,
)

__all__ = [
    "COMBINATIONS",
    "DESCRIPTIONS",
    "MATRIX_DEFENCES",
    "SINGLE",
    "VARIANTS",
    "Defence",
    "DefenceContext",
    "DefenceLog",
    "NoDefence",
    "Stack",
    "defence_names",
    "get_defence",
]
