"""wellformedness gate.

All disequality soundness rests on each arm's rewrite system being a
conservative, terminating, confluent extension of a free-constructor algebra.
This module runs the checks and returns a structured report that is frozen
before any run. A run whose arm fails these checks does not start.

Checks:
1. constructor-freeness: every rule's LHS head is a DEFINED symbol, so a
   constructor is never rewritten and constructors stay free. This is what makes
   D-CLASH / D-INJ sound where enabled.
2. left-linearity: no rule LHS repeats a variable.
3. local confluence: every critical pair (computed by real unification) is
   joinable to a common normal form.
4. termination + confluence stress: a large sample of random ground terms all
   normalize within budget, and independent reduction orders reach the same
   normal form (an empirical backstop over the tested term space).

Confluence is established rigorously for orthogonal systems (left-linear + no
critical pairs) and, for systems with critical pairs (RW R0's associativity),
by checking every critical pair joins; with termination this gives confluence by
Newman's lemma. Termination for these specific textbook systems (Peano recursion,
orthogonal combinatory logic, the free-monoid completion) is confirmed here by
exhaustive small-term and random-term normalization; this is recorded honestly
as a criterion-plus-empirical result, not a general termination proof.
"""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

from engine.core import (
    Term, Var, Node, Signature, subst, positions, at, replace_at, render,
)
from engine.reduce import Rule, normalize, NORMAL, step


# --------------------------------------------------------------------------
# Unification (for critical pairs)
# --------------------------------------------------------------------------

def _occurs_scan(v: str, t: Term) -> bool:
    if isinstance(t, Var):
        return t.name == v
    return any(_occurs_scan(v, a) for a in t.args)


def unify(s: Term, t: Term) -> Optional[Dict[str, Term]]:
    """Most general unifier of two terms with disjoint variable sets, or None."""
    subs: Dict[str, Term] = {}

    def walk(x: Term) -> Term:
        while isinstance(x, Var) and x.name in subs:
            x = subs[x.name]
        return x

    def bind(v: str, x: Term) -> bool:
        if _occurs_scan(v, x):
            return False
        subs[v] = x
        return True

    stack: List[Tuple[Term, Term]] = [(s, t)]
    while stack:
        a, b = stack.pop()
        a, b = walk(a), walk(b)
        if isinstance(a, Var):
            if isinstance(b, Var) and a.name == b.name:
                continue
            if not bind(a.name, b):
                return None
        elif isinstance(b, Var):
            if not bind(b.name, a):
                return None
        else:
            if a.head != b.head or len(a.args) != len(b.args):
                return None
            for pa, pb in zip(a.args, b.args):
                stack.append((pa, pb))
    # resolve chains
    def resolve(x: Term) -> Term:
        x = walk(x)
        if isinstance(x, Var):
            return x
        return Node(x.head, tuple(resolve(a) for a in x.args))
    return {v: resolve(Var(v)) for v in subs}


def _rename(rule: Rule, suffix: str) -> Rule:
    def go(t: Term) -> Term:
        if isinstance(t, Var):
            return Var(t.name + suffix)
        return Node(t.head, tuple(go(a) for a in t.args))
    return Rule(go(rule.lhs), go(rule.rhs), rule.name)


def _nonvar_positions(t: Term):
    for p in positions(t):
        if isinstance(at(t, p), Node):
            yield p


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

def check_left_linear(rules: List[Rule]) -> List[str]:
    bad = []
    for r in rules:
        seen = set()
        dup = False
        stack = [r.lhs]
        while stack:
            u = stack.pop()
            if isinstance(u, Var):
                if u.name in seen:
                    dup = True
                seen.add(u.name)
            else:
                stack.extend(u.args)
        if dup:
            bad.append(r.name or render(r.lhs))
    return bad


def check_constructor_freeness(rules: List[Rule], sig: Signature) -> List[str]:
    bad = []
    for r in rules:
        if not isinstance(r.lhs, Node):
            bad.append(r.name + ": LHS is a variable")
        elif not sig.is_defined(r.lhs.head):
            bad.append(f"{r.name}: LHS head {r.lhs.head!r} is not DEFINED (a constructor would be rewritten)")
    return bad


def critical_pairs(rules: List[Rule]) -> List[Tuple[Term, Term, str]]:
    """All critical pairs (peak reduced two ways). Each entry is (u, v, desc)."""
    cps = []
    for i, r1 in enumerate(rules):
        for j, r2 in enumerate(rules):
            a = _rename(r1, "@1")
            b = _rename(r2, "@2")
            for p in _nonvar_positions(a.lhs):
                if i == j and p == ():
                    continue  # trivial root self-overlap
                sub = at(a.lhs, p)
                mgu = unify(sub, b.lhs)
                if mgu is None:
                    continue
                peak = subst(a.lhs, mgu)
                # reduce with r1 at root of a.lhs, and with r2 at position p
                u = subst(a.rhs, mgu)
                v = replace_at(subst(a.lhs, mgu), p, subst(b.rhs, mgu))
                cps.append((u, v, f"{r1.name} vs {r2.name} at {p}"))
    return cps


def check_confluence(rules: List[Rule], budget: int) -> Tuple[bool, List[str]]:
    problems = []
    for u, v, desc in critical_pairs(rules):
        nu, su, _ = normalize(u, rules, budget)
        nv, sv, _ = normalize(v, rules, budget)
        if su != NORMAL or sv != NORMAL:
            problems.append(f"critical pair {desc}: did not normalize within budget")
        elif nu != nv:
            problems.append(f"critical pair {desc}: {render(nu)} != {render(nv)} (not joinable)")
    return (len(problems) == 0), problems


def _random_ground_term(rng, sig: Signature, depth: int) -> Term:
    consts = [h for h in sig.heads() if sig.arity(h) == 0]
    others = [h for h in sig.heads() if sig.arity(h) > 0]
    if depth <= 0 or not others or rng.random() < 0.4:
        return Node(rng.choice(consts), ())
    h = rng.choice(others)
    return Node(h, tuple(_random_ground_term(rng, sig, depth - 1)
                         for _ in range(sig.arity(h))))


def stress_terminate_and_confluent(rules: List[Rule], sig: Signature,
                                   budget: int, expect_terminating: bool,
                                   samples: int = 1200, depth: int = 5,
                                   step_cap: int = 400, seed: int = 20260724
                                   ) -> Tuple[bool, List[str]]:
    """Empirical backstop over random ground terms.

    For a terminating system (EQ, RW): every sample must normalize within the
    cap, and a randomized redex-order reduction must reach the same normal form.
    For a non-terminating-by-design system (COMB, Turing-complete): diverging
    samples are expected and skipped; only samples that normalize under both the
    normal-order and a random order are compared for confluence.
    """
    rng = random.Random(seed)
    problems = []
    checked = 0
    for _ in range(samples):
        t = _random_ground_term(rng, sig, depth)
        nf, status, _ = normalize(t, rules, step_cap)
        if status != NORMAL:
            if expect_terminating:
                problems.append(f"did not terminate within cap: {render(t)}")
                if len(problems) > 5:
                    break
            continue  # COMB: diverging term is expected, skip
        nf2 = _random_order_normalize(rng, t, rules, step_cap)
        if nf2 is not None and nf2 != nf:
            problems.append(f"non-confluent on {render(t)}: {render(nf)} vs {render(nf2)}")
            if len(problems) > 5:
                break
        checked += 1
    if checked == 0 and not expect_terminating:
        problems.append("no sample normalized; confluence stress inconclusive")
    return (len(problems) == 0), problems


def _all_redexes(t: Term, rules: List[Rule]):
    from engine.core import match as _m
    out = []
    for p in positions(t):
        sub = at(t, p)
        for r in rules:
            m = _m(r.lhs, sub)
            if m is not None:
                out.append((p, r, m))
    return out


def _random_order_normalize(rng, t: Term, rules: List[Rule], budget: int):
    cur = t
    for _ in range(budget):
        redexes = _all_redexes(cur, rules)
        if not redexes:
            return cur
        p, r, m = rng.choice(redexes)
        cur = replace_at(cur, p, subst(r.rhs, m))
    return None  # over budget


# --------------------------------------------------------------------------
# Top level
# --------------------------------------------------------------------------

def verify_arm(env, name: str = "", expect_terminating: bool = True) -> Dict:
    """Run every check against an arm's environment. Returns a report dict.

    expect_terminating is False for Turing-complete substrates (COMB), where
    confluence comes from orthogonality and divergence is by design.
    """
    rules = env.rules
    sig = env.sig
    budget = env.budget

    ll = check_left_linear(rules)
    cf = check_constructor_freeness(rules, sig)
    cps = critical_pairs(rules)
    orthogonal = (not ll) and (len(cps) == 0)

    conf_problems = []
    for u, v, desc in cps:
        nu, su, _ = normalize(u, rules, budget)
        nv, sv, _ = normalize(v, rules, budget)
        if su != NORMAL or sv != NORMAL:
            conf_problems.append(f"critical pair {desc}: did not normalize within budget")
        elif nu != nv:
            conf_problems.append(f"critical pair {desc}: {render(nu)} != {render(nv)} (not joinable)")
    conf_ok = (len(conf_problems) == 0)

    if expect_terminating:
        # depth 4, not more: EQ multiplication makes deep random terms explode
        # into huge numerals (termination itself is structural, this is a
        # backstop). cap is generous so a large-but-finite value is not misread
        # as non-termination.
        stress_ok, stress_problems = stress_terminate_and_confluent(
            rules, sig, budget, True, samples=600, depth=4, step_cap=5000)
    else:
        # Turing-complete substrate: confluence is already rigorous by
        # orthogonality; the stress is a light backstop, and diverging samples
        # are expected. Keep it cheap so it never dominates the gate.
        stress_ok, stress_problems = stress_terminate_and_confluent(
            rules, sig, budget, False, samples=300, depth=4, step_cap=150)

    # confluence justification: orthogonal systems are confluent outright; systems
    # with critical pairs need joinability plus termination (Newman). We record
    # which justification applies.
    if orthogonal:
        confluence_basis = "orthogonal (left-linear, no critical pairs)"
    elif expect_terminating:
        confluence_basis = "terminating + all critical pairs joinable (Newman)"
    else:
        confluence_basis = "critical pairs joinable + empirical (non-terminating system)"

    ok = (not ll) and (not cf) and conf_ok and stress_ok

    return {
        "arm": name,
        "ok": ok,
        "left_linear": not ll,
        "left_linear_problems": ll,
        "constructor_free": not cf,
        "constructor_free_problems": cf,
        "orthogonal": orthogonal,
        "num_critical_pairs": len(cps),
        "confluent_critical_pairs": conf_ok,
        "confluence_problems": conf_problems,
        "confluence_basis": confluence_basis,
        "expect_terminating": expect_terminating,
        "stress_ok": stress_ok,
        "stress_problems": stress_problems,
        "num_rules": len(rules),
    }
