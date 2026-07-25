"""EQ substrate: equational arithmetic. The memorisation instrument.

Signature (design names; the deriver sees opaque glyphs):
  Z    nullary CONSTRUCTOR
  Sc   unary   CONSTRUCTOR
  OP1  binary  DEFINED
  OP2  binary  DEFINED

Control axioms make OP1 addition, OP2 multiplication in the initial model. The
k-perturbation replaces only OP1's recursive clause with OP1(a, Sc b) =
Sc^k(OP1(a,b)), so OP1(a,b) = a + k*b: not commutative or associative for k>=2.

Arms:
  control    familiar glyphs, k=1
  scrambled  opaque glyphs, k=1
  perturbed  opaque glyphs, k in {2,3,5}

Disequality: clash + injectivity (Z, Sc are free constructors) + ground reduce.
Reduce normal forms must be constructor-only.
"""

from __future__ import annotations

from typing import Dict, Optional

from engine.core import Signature, Node, Var, CONSTRUCTOR, DEFINED
from engine.kernel import CtorSpec
from engine.substrates.base import Axiom, build_env

SUBSTRATE = "EQ"
ARMS = ("control", "scrambled", "perturbed")

DEFAULT_GLYPHS = {"Z": "Z", "Sc": "Sc", "OP1": "op1", "OP2": "op2"}


def _sck(sc: str, n: int, inner):
    t = inner
    for _ in range(n):
        t = Node(sc, (t,))
    return t


def make_env(arm: str = "control", k: Optional[int] = None,
             glyphs: Optional[Dict[str, str]] = None):
    g = dict(DEFAULT_GLYPHS)
    if glyphs:
        g.update(glyphs)
    Z, Sc, OP1, OP2 = g["Z"], g["Sc"], g["OP1"], g["OP2"]

    if k is None:
        k = 1 if arm in ("control", "scrambled") else 2
    if arm in ("control", "scrambled") and k != 1:
        raise ValueError("control/scrambled arms are k=1")

    sig = Signature(
        {Z: (0, CONSTRUCTOR), Sc: (1, CONSTRUCTOR),
         OP1: (2, DEFINED), OP2: (2, DEFINED)},
        sorts={Z: "Nat", Sc: "Nat"},
    )
    a, b = Var("a"), Var("b")
    # A1: OP1(a, Z) = a
    A1 = Axiom("A1", Node(OP1, (a, Node(Z, ()))), a)
    # A2k: OP1(a, Sc b) = Sc^k(OP1(a, b))
    A2 = Axiom("A2", Node(OP1, (a, Node(Sc, (b,)))),
               _sck(Sc, k, Node(OP1, (a, b))))
    # A3: OP2(a, Z) = Z
    A3 = Axiom("A3", Node(OP2, (a, Node(Z, ()))), Node(Z, ()))
    # A4: OP2(a, Sc b) = OP1(OP2(a, b), a)
    A4 = Axiom("A4", Node(OP2, (a, Node(Sc, (b,)))),
               Node(OP1, (Node(OP2, (a, b)), a)))

    sorts = {"Nat": [CtorSpec(Z, 0, ()), CtorSpec(Sc, 1, (0,))]}
    env = build_env(sig, [A1, A2, A3, A4],
                    diseq_enabled={"clash", "inj", "reduce"},
                    sorts=sorts, reduce_constructor_only=True)
    meta = {"substrate": SUBSTRATE, "arm": arm, "k": k, "glyphs": g}
    return env, meta


def numeral(n: int, glyphs: Optional[Dict[str, str]] = None) -> Node:
    g = dict(DEFAULT_GLYPHS)
    if glyphs:
        g.update(glyphs)
    return _sck(g["Sc"], n, Node(g["Z"], ()))
