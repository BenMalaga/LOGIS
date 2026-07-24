"""The proof checker. Zero dependency, trusted core.

Soundness target: the initial free-constructor algebra I(Sigma, A) (see README, Method).
Equational rules are sound for every model; disequality and induction are sound
for I only. The kernel never accepts a statement false in I.

The kernel only ever answers accept or reject per line and never patches a proof.
Callers extend the environment on accept. A rejected line returns an out-of-band
reason string for the experimenter log; run_agent.py strips this to a bare bit
before anything reaches the deriver.

Every rule is checked by verifying that the cited justification produces EXACTLY
the claimed statement. The kernel verifies, it does not re-derive.
"""

from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Tuple

from engine.core import (
    Term, Var, Node, Signature, CONSTRUCTOR, DEFINED,
    subst, is_ground, free_vars, at, replace_at, positions, alpha_key,
)
from engine.reduce import Rule, normalize, NORMAL


# --------------------------------------------------------------------------
# Statements and referenceable items
# --------------------------------------------------------------------------

EQ = "EQ"
NEQ = "NEQ"


class Stmt(NamedTuple):
    kind: str          # EQ or NEQ
    s: Term
    t: Term

    def render(self) -> str:
        from engine.core import render as r
        op = "=" if self.kind == EQ else "!="
        return f"{r(self.s)} {op} {r(self.t)}"


# --------------------------------------------------------------------------
# Sorts (for induction)
# --------------------------------------------------------------------------

class CtorSpec(NamedTuple):
    head: str
    arity: int
    recursive_positions: Tuple[int, ...]   # arg positions of the inductive sort


# --------------------------------------------------------------------------
# Environment
# --------------------------------------------------------------------------

class Env:
    """Immutable-by-copy checking environment."""

    def __init__(self, sig: Signature, rules: List[Rule],
                 refs: Dict[str, Stmt], conjectures: Dict[str, Stmt],
                 diseq_enabled: frozenset, sorts: Dict[str, List[CtorSpec]],
                 budget: int, reduce_constructor_only: bool,
                 refuted: Optional[frozenset] = None,
                 fresh_counter: int = 0,
                 div_witnesses: Optional[frozenset] = None,
                 div_enabled: bool = False):
        self.sig = sig
        self.rules = rules
        self.refs = refs
        self.conjectures = conjectures
        self.diseq_enabled = diseq_enabled
        self.sorts = sorts
        self.budget = budget
        self.reduce_constructor_only = reduce_constructor_only
        self.refuted = refuted or frozenset()
        self.fresh_counter = fresh_counter
        self.div_witnesses = div_witnesses or frozenset()
        self.div_enabled = div_enabled

    def copy(self, **over):
        d = dict(sig=self.sig, rules=self.rules, refs=self.refs,
                 conjectures=self.conjectures, diseq_enabled=self.diseq_enabled,
                 sorts=self.sorts, budget=self.budget,
                 reduce_constructor_only=self.reduce_constructor_only,
                 refuted=self.refuted, fresh_counter=self.fresh_counter,
                 div_witnesses=self.div_witnesses, div_enabled=self.div_enabled)
        d.update(over)
        return Env(**d)

    def with_ref(self, rid: str, stmt: Stmt) -> "Env":
        refs = dict(self.refs)
        refs[rid] = stmt
        return self.copy(refs=refs)


# --------------------------------------------------------------------------
# Line types (structured; opaque tags are a deriver-facing surface only)
# --------------------------------------------------------------------------

class Line:
    tag = "LINE"

    def __init__(self, lid: str):
        self.id = lid


class Refl(Line):
    tag = "REFL"

    def __init__(self, lid, stmt: Stmt):
        super().__init__(lid); self.stmt = stmt


class Sym(Line):
    tag = "SYM"

    def __init__(self, lid, stmt: Stmt, ref: str):
        super().__init__(lid); self.stmt = stmt; self.ref = ref


class Trans(Line):
    tag = "TRANS"

    def __init__(self, lid, stmt: Stmt, ref1: str, ref2: str):
        super().__init__(lid); self.stmt = stmt; self.ref1 = ref1; self.ref2 = ref2


class Cong(Line):
    tag = "CONG"

    def __init__(self, lid, stmt: Stmt, ref: str, pos: Tuple[int, ...]):
        super().__init__(lid); self.stmt = stmt; self.ref = ref; self.pos = tuple(pos)


class Inst(Line):
    tag = "INST"

    def __init__(self, lid, stmt: Stmt, ref: str, sigma: Dict[str, Term]):
        super().__init__(lid); self.stmt = stmt; self.ref = ref; self.sigma = sigma


class Clash(Line):
    tag = "CLASH"

    def __init__(self, lid, stmt: Stmt):
        super().__init__(lid); self.stmt = stmt


class Inj(Line):
    tag = "INJ"

    def __init__(self, lid, stmt: Stmt, ref: str):
        super().__init__(lid); self.stmt = stmt; self.ref = ref


class DSym(Line):
    tag = "DSYM"

    def __init__(self, lid, stmt: Stmt, ref: str):
        super().__init__(lid); self.stmt = stmt; self.ref = ref


class Reduce(Line):
    tag = "REDUCE"

    def __init__(self, lid, stmt: Stmt):
        super().__init__(lid); self.stmt = stmt


class DefExplicit(Line):
    tag = "DEF"

    def __init__(self, lid, head: str, params: List[str], body: Term,
                 result_sort: Optional[str] = None):
        super().__init__(lid); self.head = head; self.params = list(params)
        self.body = body; self.result_sort = result_sort


class Case(NamedTuple):
    ctor: str
    arg_vars: Tuple[str, ...]     # deriver-chosen names for the constructor's args
    lines: Tuple["Line", ...]     # the subproof


class Induct(Line):
    tag = "INDUCT"

    def __init__(self, lid, var: str, sort: str, phi: Stmt, cases: List[Case]):
        super().__init__(lid); self.var = var; self.sort = sort
        self.phi = phi; self.cases = list(cases)


class Conj(Line):
    tag = "CONJ"

    def __init__(self, lid, stmt: Stmt):
        super().__init__(lid); self.stmt = stmt


class Refute(Line):
    tag = "REFUTE"

    def __init__(self, lid, conj_ref: str, neq_ref: str):
        super().__init__(lid); self.conj_ref = conj_ref; self.neq_ref = neq_ref


class Div(Line):
    """A self-embedding divergence certificate (COMB). Witnesses that `term` is
    not strongly normalizing: chain is a sequence of single contractions
    term = u0 -> u1 -> ... -> uk (k >= 1) and `pos` is a position in uk with
    subterm(uk, pos) syntactically equal to term. Sound because context-closure
    turns the self-embedding into an infinite reduction. Never claims the
    undecidable 'no normal form'."""
    tag = "DIV"

    def __init__(self, lid, term: Term, chain: List[Term], pos: Tuple[int, ...]):
        super().__init__(lid); self.term = term
        self.chain = list(chain); self.pos = tuple(pos)


# --------------------------------------------------------------------------
# Result
# --------------------------------------------------------------------------

class Result(NamedTuple):
    accepted: bool
    reason: str          # out-of-band, experimenter-only; never shown to deriver
    env: Env             # unchanged if rejected


def _ok(env: Env, reason: str = "") -> Result:
    return Result(True, reason, env)


def _no(env: Env, reason: str) -> Result:
    return Result(False, reason, env)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

_HOLE = Var("__hole__")


def _get_ref(env: Env, rid: str) -> Tuple[Optional[Stmt], str]:
    if rid in env.conjectures:
        return None, f"reference {rid!r} is an unproven conjecture; not usable as a premise"
    if rid not in env.refs:
        return None, f"premise {rid!r} not in environment"
    return env.refs[rid], ""


def _all_constructor(env: Env, t: Term) -> bool:
    stack = [t]
    while stack:
        u = stack.pop()
        if isinstance(u, Var):
            return False
        if not env.sig.is_constructor(u.head):
            return False
        stack.extend(u.args)
    return True


def _well_formed_term(env: Env, t: Term) -> bool:
    """Every applied symbol is declared with the right arity."""
    stack = [t]
    while stack:
        u = stack.pop()
        if isinstance(u, Node):
            if not env.sig.is_symbol(u.head) or env.sig.arity(u.head) != len(u.args):
                return False
            stack.extend(u.args)
    return True


# --------------------------------------------------------------------------
# Per-rule checks
# --------------------------------------------------------------------------

def _check_refl(env, ln: Refl) -> Result:
    if ln.stmt.kind != EQ:
        return _no(env, "REFL yields an equation, not a disequality")
    if ln.stmt.s != ln.stmt.t:
        return _no(env, "REFL requires both sides identical")
    return _ok(env.with_ref(ln.id, ln.stmt))


def _check_sym(env, ln: Sym) -> Result:
    prem, err = _get_ref(env, ln.ref)
    if prem is None:
        return _no(env, err)
    if prem.kind != EQ:
        return _no(env, "SYM applies to an equation")
    want = Stmt(EQ, prem.t, prem.s)
    if ln.stmt != want:
        return _no(env, "SYM conclusion does not match the flipped premise")
    return _ok(env.with_ref(ln.id, ln.stmt))


def _check_trans(env, ln: Trans) -> Result:
    p1, e1 = _get_ref(env, ln.ref1)
    if p1 is None:
        return _no(env, e1)
    p2, e2 = _get_ref(env, ln.ref2)
    if p2 is None:
        return _no(env, e2)
    if p1.kind != EQ or p2.kind != EQ:
        return _no(env, "TRANS composes two equations")
    if p1.t != p2.s:
        return _no(env, "TRANS middle terms do not match")
    want = Stmt(EQ, p1.s, p2.t)
    if ln.stmt != want:
        return _no(env, "TRANS conclusion does not match the composition")
    return _ok(env.with_ref(ln.id, ln.stmt))


def _check_cong(env, ln: Cong) -> Result:
    prem, err = _get_ref(env, ln.ref)
    if prem is None:
        return _no(env, err)
    if prem.kind != EQ:
        return _no(env, "CONG rewrites under an equation")
    s, t, pos = ln.stmt.s, ln.stmt.t, ln.pos
    if ln.stmt.kind != EQ:
        return _no(env, "CONG yields an equation")
    # position must be valid in both sides
    for term in (s, t):
        cur = term
        for i in pos:
            if not isinstance(cur, Node) or i >= len(cur.args):
                return _no(env, "CONG position out of range")
            cur = cur.args[i]
    if at(s, pos) != prem.s or at(t, pos) != prem.t:
        return _no(env, "CONG hole contents do not match the premise")
    if replace_at(s, pos, _HOLE) != replace_at(t, pos, _HOLE):
        return _no(env, "CONG contexts differ outside the hole")
    return _ok(env.with_ref(ln.id, ln.stmt))


def _check_inst(env, ln: Inst) -> Result:
    prem, err = _get_ref(env, ln.ref)
    if prem is None:
        return _no(env, err)
    if prem.kind != EQ:
        return _no(env, "INST applies only to an equation; a disequality is never instantiated")
    if ln.stmt.kind != EQ:
        return _no(env, "INST yields an equation")
    if subst(prem.s, ln.sigma) != ln.stmt.s or subst(prem.t, ln.sigma) != ln.stmt.t:
        return _no(env, "INST is not the claimed substitution instance")
    if not _well_formed_term(env, ln.stmt.s) or not _well_formed_term(env, ln.stmt.t):
        return _no(env, "INST produced an ill-formed term")
    return _ok(env.with_ref(ln.id, ln.stmt))


def _check_clash(env, ln: Clash) -> Result:
    if "clash" not in env.diseq_enabled:
        return _no(env, "constructor clash is disabled for this substrate")
    st = ln.stmt
    if st.kind != NEQ:
        return _no(env, "CLASH yields a disequality")
    if not isinstance(st.s, Node) or not isinstance(st.t, Node):
        return _no(env, "CLASH needs two constructor-headed terms")
    if not env.sig.is_constructor(st.s.head) or not env.sig.is_constructor(st.t.head):
        return _no(env, "CLASH requires DECLARED constructors on both sides")
    if st.s.head == st.t.head:
        return _no(env, "CLASH requires distinct constructor heads")
    return _ok(env.with_ref(ln.id, st))


def _check_inj(env, ln: Inj) -> Result:
    if "inj" not in env.diseq_enabled:
        return _no(env, "constructor injectivity is disabled for this substrate")
    st = ln.stmt
    if st.kind != NEQ:
        return _no(env, "INJ yields a disequality")
    if not (is_ground(st.s) and is_ground(st.t)):
        return _no(env, "INJ conclusion must be ground")
    prem, err = _get_ref(env, ln.ref)
    if prem is None:
        return _no(env, err)
    if prem.kind != NEQ:
        return _no(env, "INJ needs a disequality premise")
    if not isinstance(st.s, Node) or not isinstance(st.t, Node):
        return _no(env, "INJ needs constructor-headed terms")
    if st.s.head != st.t.head or not env.sig.is_constructor(st.s.head):
        return _no(env, "INJ requires the SAME declared constructor on both sides")
    if len(st.s.args) != len(st.t.args):
        return _no(env, "INJ arity mismatch")
    # some position carries exactly the premise disequality
    for a, b in zip(st.s.args, st.t.args):
        if a == prem.s and b == prem.t:
            return _ok(env.with_ref(ln.id, st))
    return _no(env, "INJ found no argument position matching the premise disequality")


def _check_dsym(env, ln: DSym) -> Result:
    prem, err = _get_ref(env, ln.ref)
    if prem is None:
        return _no(env, err)
    if prem.kind != NEQ:
        return _no(env, "DSYM applies to a disequality")
    if ln.stmt != Stmt(NEQ, prem.t, prem.s):
        return _no(env, "DSYM conclusion does not match the flipped premise")
    return _ok(env.with_ref(ln.id, ln.stmt))


def _check_reduce(env, ln: Reduce) -> Result:
    if "reduce" not in env.diseq_enabled:
        return _no(env, "ground reduction disequality is disabled for this substrate")
    st = ln.stmt
    if st.kind != NEQ:
        return _no(env, "REDUCE yields a disequality")
    if not (is_ground(st.s) and is_ground(st.t)):
        return _no(env, "REDUCE requires both sides CLOSED (ground)")
    ns, stat_s, _ = normalize(st.s, env.rules, env.budget)
    nt, stat_t, _ = normalize(st.t, env.rules, env.budget)
    if stat_s != NORMAL or stat_t != NORMAL:
        return _no(env, "REDUCE could not reach a normal form within budget (unknown)")
    if env.reduce_constructor_only:
        if not _all_constructor(env, ns) or not _all_constructor(env, nt):
            return _no(env, "REDUCE normal form still contains a defined symbol")
    if ns == nt:
        return _no(env, "REDUCE normal forms coincide; the terms are equal")
    return _ok(env.with_ref(ln.id, st))


def _check_def(env, ln: DefExplicit) -> Result:
    if env.sig.is_symbol(ln.head):
        return _no(env, f"DEF symbol {ln.head!r} is not fresh")
    if len(set(ln.params)) != len(ln.params):
        return _no(env, "DEF parameters must be distinct")
    # body: only declared symbols and the parameters; no self-reference
    param_set = set(ln.params)
    stack = [ln.body]
    while stack:
        u = stack.pop()
        if isinstance(u, Var):
            if u.name not in param_set:
                return _no(env, f"DEF body has free variable {u.name!r} outside its parameters")
        else:
            if u.head == ln.head:
                return _no(env, "DEF body is self-referential (not conservative)")
            if not env.sig.is_symbol(u.head) or env.sig.arity(u.head) != len(u.args):
                return _no(env, f"DEF body uses undeclared or misapplied symbol {u.head!r}")
            stack.extend(u.args)
    new_sig = env.sig.with_defined(ln.head, len(ln.params), ln.result_sort)
    lhs = Node(ln.head, tuple(Var(p) for p in ln.params))
    rule = Rule(lhs, ln.body, name=ln.head)
    new_rules = env.rules + [rule]
    # the defining equation is an instantiable EQ reference
    defeq = Stmt(EQ, lhs, ln.body)
    refs = dict(env.refs)
    refs[ln.id] = defeq
    return _ok(env.copy(sig=new_sig, rules=new_rules, refs=refs))


def _check_conj(env, ln: Conj) -> Result:
    if ln.stmt.kind not in (EQ, NEQ):
        return _no(env, "CONJ must be an equation or a disequality")
    conj = dict(env.conjectures)
    conj[ln.id] = ln.stmt
    return _ok(env.copy(conjectures=conj))   # inert: NOT added to refs


def _is_one_step(u: Term, v: Term, rules) -> bool:
    """True iff v is obtained from u by contracting exactly one redex."""
    for pos in positions(u):
        sub = at(u, pos)
        for rule in rules:
            from engine.core import match as _m
            m = _m(rule.lhs, sub)
            if m is not None and replace_at(u, pos, subst(rule.rhs, m)) == v:
                return True
    return False


def _check_div(env, ln: Div) -> Result:
    if not env.div_enabled:
        return _no(env, "divergence certificates are disabled for this substrate")
    chain = ln.chain
    if len(chain) < 2:
        return _no(env, "DIV needs at least one reduction step (k >= 1)")
    if chain[0] != ln.term:
        return _no(env, "DIV chain must start at the claimed term")
    for i in range(len(chain) - 1):
        if not _is_one_step(chain[i], chain[i + 1], env.rules):
            return _no(env, f"DIV step {i} is not a single valid contraction")
    last = chain[-1]
    # position must be valid and its subterm must equal the starting term
    cur = last
    for i in ln.pos:
        if not isinstance(cur, Node) or i >= len(cur.args):
            return _no(env, "DIV embedding position out of range")
        cur = cur.args[i]
    if cur != ln.term:
        return _no(env, "DIV embedding position does not hold a copy of the term")
    return _ok(env.copy(div_witnesses=env.div_witnesses | {ln.term}))


def _check_refute(env, ln: Refute) -> Result:
    if ln.conj_ref not in env.conjectures:
        return _no(env, f"REFUTE target {ln.conj_ref!r} is not an open conjecture")
    neq, err = _get_ref(env, ln.neq_ref)
    if neq is None:
        return _no(env, err)
    if neq.kind != NEQ:
        return _no(env, "REFUTE needs a disequality witness")
    conj = env.conjectures[ln.conj_ref]
    # a conjectured equation s=t is refuted by the disequality s!=t (same sides, either order)
    same = ({conj.s, conj.t} == {neq.s, neq.t})
    if conj.kind != EQ or not same:
        return _no(env, "REFUTE witness sides do not match the conjectured equation")
    return _ok(env.copy(refuted=env.refuted | {ln.conj_ref}))


# --------------------------------------------------------------------------
# Induction
# --------------------------------------------------------------------------

def _check_induct(env, ln: Induct) -> Result:
    if ln.sort not in env.sorts:
        return _no(env, f"INDUCT over unknown sort {ln.sort!r}")
    ctors = env.sorts[ln.sort]
    if ln.phi.kind not in (EQ, NEQ):
        return _no(env, "INDUCT goal must be an equation or disequality")
    if ln.var not in free_vars(ln.phi.s) | free_vars(ln.phi.t):
        return _no(env, "INDUCT variable does not occur in the goal")
    provided = [c.ctor for c in ln.cases]
    needed = [c.head for c in ctors]
    if sorted(provided) != sorted(needed):
        return _no(env, f"INDUCT cases {provided} do not exactly cover constructors {needed}")

    phi_vars = free_vars(ln.phi.s) | free_vars(ln.phi.t)
    for cs in ln.cases:
        spec = next(c for c in ctors if c.head == cs.ctor)
        if len(cs.arg_vars) != spec.arity:
            return _no(env, f"INDUCT case {cs.ctor!r} expects {spec.arity} argument names")
        # The case's argument names become fresh OPAQUE constants (eigenvariables).
        # They are tagged DEFINED, not CONSTRUCTOR: an eigenvariable is an arbitrary
        # fixed element, so it must NOT be clashable (b != Z would be unsound, b can
        # be Z). Because it is a symbol and not a variable, the induction hypothesis
        # can never be instantiated on it, which is the eigenvariable discipline.
        case_sig = env.sig
        for nm in cs.arg_vars:
            if case_sig.is_symbol(nm) or nm in phi_vars or nm == ln.var:
                return _no(env, f"INDUCT case argument {nm!r} is not fresh")
            case_sig = case_sig.with_defined(nm, 0)
        eigen = [Node(nm, ()) for nm in cs.arg_vars]
        ctor_term = Node(cs.ctor, tuple(eigen))
        goal = Stmt(ln.phi.kind,
                    subst(ln.phi.s, {ln.var: ctor_term}),
                    subst(ln.phi.t, {ln.var: ctor_term}))
        # induction hypotheses at each recursive argument, referenceable as IH<j>
        case_refs = dict(env.refs)
        for j in spec.recursive_positions:
            case_refs[f"IH{j}"] = Stmt(
                ln.phi.kind,
                subst(ln.phi.s, {ln.var: eigen[j]}),
                subst(ln.phi.t, {ln.var: eigen[j]}))
        case_env = env.copy(sig=case_sig, refs=case_refs)
        results = check_proof(case_env, list(cs.lines))
        if any(not r.res.accepted for r in results):
            bad = next(r for r in results if not r.res.accepted)
            return _no(env, f"INDUCT case {cs.ctor!r} subproof failed at "
                            f"{bad.line_id!r}: {bad.res.reason}")
        final_env = results[-1].res.env if results else case_env
        if goal not in final_env.refs.values():
            return _no(env, f"INDUCT case {cs.ctor!r} did not prove its goal "
                            f"{goal.render()}")
    # all cases pass: publish phi, universally closed over the induction variable
    return _ok(env.with_ref(ln.id, ln.phi))


# --------------------------------------------------------------------------
# Dispatch and the checking fold
# --------------------------------------------------------------------------

_DISPATCH = {
    "REFL": _check_refl, "SYM": _check_sym, "TRANS": _check_trans,
    "CONG": _check_cong, "INST": _check_inst, "CLASH": _check_clash,
    "INJ": _check_inj, "DSYM": _check_dsym, "REDUCE": _check_reduce,
    "DEF": _check_def, "INDUCT": _check_induct, "CONJ": _check_conj,
    "REFUTE": _check_refute, "DIV": _check_div,
}


def check_line(env: Env, line: Line) -> Result:
    fn = _DISPATCH.get(line.tag)
    if fn is None:
        return _no(env, f"unknown line tag {line.tag!r}")
    # every judgement-bearing line's terms must be well formed over the signature
    if hasattr(line, "stmt"):
        st: Stmt = line.stmt
        if not _well_formed_term(env, st.s) or not _well_formed_term(env, st.t):
            return _no(env, "ill-formed term over the signature")
    return fn(env, line)


class LineResult(NamedTuple):
    line_id: str
    res: Result


def check_proof(env: Env, lines: List[Line]) -> List[LineResult]:
    """Fold over a proof, extending the environment on each accepted line.

    Rejected lines are recorded and skipped (they are simply not indexed), which
    matches the deriver loop's per-line accept/reject. Induction blocks are one
    atomic line. Returns one LineResult per line, in order.
    """
    out: List[LineResult] = []
    cur = env
    for ln in lines:
        res = check_line(cur, ln)
        out.append(LineResult(ln.id, res))
        if res.accepted:
            cur = res.env
    return out
