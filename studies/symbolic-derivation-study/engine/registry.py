"""Registry of substrates, arms, and per-substrate facts used by the gate,
the arm generator, and the experiment runner."""

from __future__ import annotations

from typing import Iterator, Optional, Tuple

from engine.substrates import COMB, EQ, RW

SUBSTRATES = {"COMB": COMB, "EQ": EQ, "RW": RW}

# Turing-complete substrates are non-terminating by design (divergence is a
# landmark); their confluence comes from orthogonality, not termination.
TERMINATING = {"COMB": False, "EQ": True, "RW": True}

# EQ sweeps k; k=1 is the true-theorem control shared by control/scrambled.
EQ_K = {"control": (1,), "scrambled": (1,), "perturbed": (2, 3, 5)}


def arm_specs() -> Iterator[Tuple[str, str, Optional[int]]]:
    """Yield (substrate, arm, k) for every arm in the study. k is None outside EQ."""
    for arm in EQ.ARMS:
        for k in EQ_K[arm]:
            yield ("EQ", arm, k)
    for arm in COMB.ARMS:
        yield ("COMB", arm, None)
    for arm in RW.ARMS:
        yield ("RW", arm, None)


def make_env(substrate: str, arm: str, k: Optional[int] = None, glyphs=None):
    mod = SUBSTRATES[substrate]
    if substrate == "EQ":
        return mod.make_env(arm, k=k, glyphs=glyphs)
    return mod.make_env(arm, glyphs=glyphs)


def arm_id(substrate: str, arm: str, k: Optional[int]) -> str:
    return f"{substrate}.{arm}" + (f".k{k}" if k is not None else "")
