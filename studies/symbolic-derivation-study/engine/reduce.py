"""normaliser.

The single trusted evaluator, shared by ground disequality (D-REDUCE), the COMB
divergence certificate, and the wellformed.py critical-pair joinability check.
Zero dependency.

Reduction is leftmost-outermost (normal order): pre-order position enumeration
visits the root before its children and left children before right, so the first
redex found is the leftmost-outermost one. Normal form means redex-free. Budget
exhaustion returns status BUDGET, which every caller treats as UNKNOWN, never as
"reached a normal form".

A Rule is an oriented equation lhs -> rhs whose rhs variables are a subset of its
lhs variables. The reducer is always given ALL active rules, including any the
deriver introduced by definitional extension, so a defined symbol is never
mistaken for an irreducible normal form.
"""

from __future__ import annotations

from typing import List, NamedTuple, Tuple

from engine.core import Term, positions, at, replace_at, subst, match


class Rule(NamedTuple):
    lhs: Term
    rhs: Term
    name: str = ""


NORMAL = "NORMAL"
BUDGET = "BUDGET"


def _find_redex(t: Term, rules: List[Rule]):
    """Return (position, rule, binding) for the leftmost-outermost redex, or None."""
    for pos in positions(t):
        sub = at(t, pos)
        for rule in rules:
            m = match(rule.lhs, sub)
            if m is not None:
                return pos, rule, m
    return None


def step(t: Term, rules: List[Rule]):
    """One leftmost-outermost contraction, or None if t is a normal form."""
    found = _find_redex(t, rules)
    if found is None:
        return None
    pos, rule, m = found
    return replace_at(t, pos, subst(rule.rhs, m))


def normalize(t: Term, rules: List[Rule], budget: int = 1000) -> Tuple[Term, str, int]:
    """Reduce t to a normal form. Returns (term, status, steps).

    status is NORMAL if the returned term is redex-free, BUDGET if the step
    budget was hit first (in which case the term is NOT a normal form).
    """
    cur = t
    steps = 0
    while True:
        found = _find_redex(cur, rules)
        if found is None:
            return cur, NORMAL, steps
        if steps >= budget:
            return cur, BUDGET, steps
        pos, rule, m = found
        cur = replace_at(cur, pos, subst(rule.rhs, m))
        steps += 1


def reduction_chain(t: Term, rules: List[Rule], max_steps: int) -> List[Term]:
    """The leftmost-outermost reduction sequence starting at t, up to max_steps
    contractions (or fewer if a normal form is reached). Used to verify a
    deriver-supplied divergence certificate against the real reducer."""
    chain = [t]
    cur = t
    for _ in range(max_steps):
        nxt = step(cur, rules)
        if nxt is None:
            break
        chain.append(nxt)
        cur = nxt
    return chain
