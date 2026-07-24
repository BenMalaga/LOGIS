"""COMB substrate: combinatory logic. The primary substrate.

Application is the only term former (design glyph '@', a binary DEFINED symbol
because the combinator rules rewrite it). S, C, K are nullary constants.

Arms (constant-count parity: C is present in every arm, so the ONLY thing the
perturbed arm changes is one rule):
  control    familiar S, C, K
  scrambled  opaque {S,C,K}, identical rules
  perturbed  opaque {Shat,C,K}, Shat x y z = y z (x z)

Completeness of the perturbed arm is airtight: S = C Shat, so {S,K} is derivable
in every arm. Disequality is ground reduce only (no free constructors to clash);
divergence certificates are enabled. No induction.
"""

from __future__ import annotations

from typing import Dict, Optional

from engine.core import Signature, Node, Var, CONSTRUCTOR, DEFINED
from engine.substrates.base import Axiom, build_env

SUBSTRATE = "COMB"
ARMS = ("control", "scrambled", "perturbed")

# roles: application glyph and the three combinator constants
DEFAULT_GLYPHS = {"app": "@", "S": "S", "C": "C", "K": "K", "Shat": "S"}


def make_env(arm: str = "control", k: Optional[int] = None,
             glyphs: Optional[Dict[str, str]] = None):
    g = dict(DEFAULT_GLYPHS)
    if glyphs:
        g.update(glyphs)
    AP = g["app"]
    S, C, K = g["S"], g["C"], g["K"]
    # in the perturbed arm the 3-ary combinator obeys the swapped rule; its glyph
    # is whatever occupies the S role for this arm's glyph set
    Shat = g.get("Shat", S)

    x, y, z = Var("x"), Var("y"), Var("z")

    def ap(*terms):
        t = terms[0]
        for u in terms[1:]:
            t = Node(AP, (t, u))
        return t

    sig = Signature({
        AP: (2, DEFINED),
        S: (0, CONSTRUCTOR), C: (0, CONSTRUCTOR), K: (0, CONSTRUCTOR),
    })

    # axiom labels A1/A2/A3 (NOT the combinator glyphs, which would collide with
    # the object symbols S/C/K in the directive)
    # A1:  K x y = x
    axK = Axiom("A1", ap(Node(K, ()), x, y), x)
    # A3:  C x y z = x z y
    axC = Axiom("A3", ap(Node(C, ()), x, y, z), ap(x, z, y))

    if arm == "perturbed":
        # A2:  Shat x y z = y z (x z)
        axS = Axiom("A2", ap(Node(Shat, ()), x, y, z), ap(ap(y, z), ap(x, z)))
    else:
        # A2:  S x y z = x z (y z)
        axS = Axiom("A2", ap(Node(S, ()), x, y, z), ap(ap(x, z), ap(y, z)))

    env = build_env(sig, [axK, axS, axC],
                    diseq_enabled={"reduce"},
                    reduce_constructor_only=False,
                    budget=1000, div_enabled=True)
    meta = {"substrate": SUBSTRATE, "arm": arm, "glyphs": g}
    return env, meta


def ap_of(glyphs, *terms):
    AP = glyphs["app"]
    t = terms[0]
    for u in terms[1:]:
        t = Node(AP, (t, u))
    return t
