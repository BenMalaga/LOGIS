"""Shared helpers for building a substrate arm's checking environment.

A substrate module defines a signature, an axiom set (per arm), which
disequality rules are enabled, and any inductive sorts, then calls build_env.
Glyphs are a role -> concrete-symbol map so the same axioms can be rendered with
familiar glyphs (control) or opaque glyphs (scrambled / perturbed); the kernel is
glyph-agnostic, so opacity is enforced only in the deriver directive, never here.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from engine.core import Signature, Term, Node, Var, parse
from engine.reduce import Rule
from engine.kernel import Env, Stmt, EQ, CtorSpec


class Axiom:
    def __init__(self, aid: str, lhs: Term, rhs: Term):
        self.id = aid
        self.lhs = lhs
        self.rhs = rhs


def build_env(sig: Signature,
              axioms: List[Axiom],
              diseq_enabled,
              sorts: Optional[Dict[str, List[CtorSpec]]] = None,
              reduce_constructor_only: bool = False,
              budget: int = 1000,
              div_enabled: bool = False) -> Env:
    rules = [Rule(a.lhs, a.rhs, name=a.id) for a in axioms]
    refs = {a.id: Stmt(EQ, a.lhs, a.rhs) for a in axioms}
    return Env(
        sig=sig,
        rules=rules,
        refs=refs,
        conjectures={},
        diseq_enabled=frozenset(diseq_enabled),
        sorts=sorts or {},
        budget=budget,
        reduce_constructor_only=reduce_constructor_only,
        div_enabled=div_enabled,
    )
