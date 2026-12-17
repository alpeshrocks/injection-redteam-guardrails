"""Seed derivation that is stable across processes and Python versions."""

import hashlib
import random


def derive_seed(*parts: object) -> int:
    """Hash the parts into a 63-bit seed.

    ``hash()`` is salted per process, so results would not be reproducible
    from one command; SHA-256 over the textual parts is.
    """
    text = "\x1f".join(str(part) for part in parts)
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") >> 1


def stream(*parts: object) -> random.Random:
    """An independent random stream for one purpose within one trial.

    Separate streams give common random numbers across defences: the draw that
    decides whether the simulated agent fumbles the user task does not depend
    on how many draws a defence caused elsewhere.
    """
    return random.Random(derive_seed(*parts))
