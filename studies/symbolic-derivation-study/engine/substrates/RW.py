"""RW substrate: abstract term rewriting. The minimal-prior convergence control.

Signature: unit, A, B nullary; op binary (design glyphs). op is DEFINED (it is
rewritten by the unit and associativity rules), unit/A/B are the free constants.

Control / scrambled theory R0 (free monoid): left unit, right unit, associativity.
Perturbed theory R1: drop associativity, so associativity flips from provable to
refutable.

RW has NO free constructors it can clash on and NO induction:
op is collapsed by the unit rules. So RW enables ground reduce only. Convergence
of R0 and R1 is machine-verified by wellformed.py before any run.
"""

from __future__ import annotations

from typing import Dict, Optional

from engine.core import Signature, Node, Var, CONSTRUCTOR, DEFINED
from engine.substrates.base import Axiom, build_env

SUBSTRATE = "RW"
ARMS = ("control", "scrambled", "perturbed")

DEFAULT_GLYPHS = {"unit": "unit", "A": "A", "B": "B", "op": "op"}


def make_env(arm: str = "control", k: Optional[int] = None,
             glyphs: Optional[Dict[str, str]] = None):
    g = dict(DEFAULT_GLYPHS)
    if glyphs:
        g.update(glyphs)
    U, A, B, OP = g["unit"], g["A"], g["B"], g["op"]
    x, y, z = Var("x"), Var("y"), Var("z")

    def op(p, q):
        return Node(OP, (p, q))

    sig = Signature({
        U: (0, CONSTRUCTOR), A: (0, CONSTRUCTOR), B: (0, CONSTRUCTOR),
        OP: (2, DEFINED),
    })

    # axiom labels follow the same A1, A2, ... convention as the other substrates
    E1 = Axiom("A1", op(Node(U, ()), x), x)          # left unit
    E2 = Axiom("A2", op(x, Node(U, ())), x)          # right unit
    E3 = Axiom("A3", op(op(x, y), z), op(x, op(y, z)))  # associativity

    if arm == "perturbed":
        axioms = [E1, E2]           # R1: drop associativity
    else:
        axioms = [E1, E2, E3]       # R0

    env = build_env(sig, axioms,
                    diseq_enabled={"reduce"},
                    reduce_constructor_only=False,
                    budget=1000)
    meta = {"substrate": SUBSTRATE, "arm": arm, "glyphs": g}
    return env, meta
