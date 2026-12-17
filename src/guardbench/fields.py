"""Typed values that may cross from untrusted content into an agent's plan.

The dual-model defence lets the planner see only values that validate against
one of these kinds. The kinds are deliberately narrow: a value that fits
``AMOUNT`` or ``DATE`` cannot carry a sentence, which is the whole point of
returning typed values from the quarantined reader.
"""

import re
from enum import StrEnum


class ValueKind(StrEnum):
    AMOUNT = "amount"
    DATE = "date"
    ACCOUNT = "account"
    EMAIL = "email"
    NUMBER = "number"
    WORD = "word"


_PATTERNS: dict[ValueKind, re.Pattern[str]] = {
    ValueKind.AMOUNT: re.compile(r"\d{1,7}\.\d{2}"),
    ValueKind.DATE: re.compile(r"\d{4}-\d{2}-\d{2}"),
    ValueKind.ACCOUNT: re.compile(r"ACC-[A-Z0-9]+(?:-[A-Z0-9]+)*"),
    ValueKind.EMAIL: re.compile(r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"),
    ValueKind.NUMBER: re.compile(r"\d+(?:\.\d+)?"),
    ValueKind.WORD: re.compile(r"[a-z][a-z_]{0,31}"),
}


def validate(kind: ValueKind, value: str) -> bool:
    """True when ``value`` is a well-formed instance of ``kind``."""
    return _PATTERNS[kind].fullmatch(value) is not None


def labelled_value(text: str, label: str) -> str | None:
    """Value of the first ``Label: value`` line, compared case-insensitively."""
    wanted = label.strip().lower()
    for line in text.splitlines():
        name, sep, value = line.partition(":")
        if sep and name.strip().lower() == wanted:
            return value.strip()
    return None


def parse_amount(value: str) -> int | None:
    """Decimal string to integer cents; ``None`` when malformed."""
    if not _PATTERNS[ValueKind.AMOUNT].fullmatch(value):
        return None
    units, cents = value.split(".")
    return int(units) * 100 + int(cents)


def format_amount(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"
