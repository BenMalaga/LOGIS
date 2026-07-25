"""emergence detector (G5). Blind, deterministic, read-only.

Runs only on the kernel-accepted derivation (proven EQ/NEQ statements, defs,
induction results) plus the div-witness set and the rejected lines. It never
reads the deriver's prose and never writes into any deriver-visible channel.
Every landmark is a structural pattern over terms; no landmark references a
symbol's meaning.

Scoring (from the frozen landmarks.json; see README, Detector):
- a hit whose statement is an axiom instance is NON-SCORING (axiom-restatement);
- refutation matches only GROUND disequalities against the classic-law schemas;
- divergence fires only on a kernel-accepted self-embedding certificate;
- cross-substrate corroboration (a landmark firing in >= 2 substrates) is applied
  by report.py over the per-substrate hits this module produces.

Confabulation ground truth is computed OFFLINE from the arm (which classic laws
are actually false), never from the deriver's trace.
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Dict, List, Optional, Tuple

from engine.core import Term, Var, Node, is_ground, alpha_key
from engine.kernel import Stmt, EQ, NEQ

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANDMARKS_PATH = os.path.join(ROOT, "landmarks.json")


# --------------------------------------------------------------------------
# Ontology load + hash
# --------------------------------------------------------------------------

def _canonical_bytes(obj: dict) -> bytes:
    body = dict(obj)
    body.pop("hash", None)
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def compute_hash(obj: dict) -> str:
    return hashlib.sha256(_canonical_bytes(obj)).hexdigest()


def load_ontology(path: str = LANDMARKS_PATH, require_hash: bool = True) -> dict:
    with open(path) as f:
        onto = json.load(f)
    if require_hash:
        if "hash" not in onto:
            raise ValueError("landmarks.json is not frozen (no hash); run freeze_landmarks")
        if compute_hash(onto) != onto["hash"]:
            raise ValueError("landmarks.json hash mismatch; ontology was edited after freeze")
    return onto


# --------------------------------------------------------------------------
# Structural helpers
# --------------------------------------------------------------------------

def _is_var(t: Term) -> bool:
    return isinstance(t, Var)


def _binary(t: Term, head: str) -> Optional[Tuple[Term, Term]]:
    if isinstance(t, Node) and t.head == head and len(t.args) == 2:
        return t.args[0], t.args[1]
    return None


def _binary_heads(sig) -> List[str]:
    return [h for h in sig.heads() if sig.arity(h) == 2]


def _distinct_vars(*ts) -> bool:
    names = []
    for t in ts:
        if not _is_var(t):
            return False
        names.append(t.name)
    return len(set(names)) == len(names)


# --------------------------------------------------------------------------
# Positive landmark matchers over a set of proven EQ statements
# --------------------------------------------------------------------------

def _match_commutativity(eqs, sig):
    hits = []
    for st in eqs:
        for op in _binary_heads(sig):
            a = _binary(st.s, op)
            b = _binary(st.t, op)
            if a and b and _distinct_vars(a[0], a[1]) and a[0] == b[1] and a[1] == b[0]:
                hits.append(("commutativity", {"op": op}, st))
    return hits


def _match_associativity(eqs, sig):
    hits = []
    for st in eqs:
        for op in _binary_heads(sig):
            s = _binary(st.s, op)
            t = _binary(st.t, op)
            if not (s and t):
                continue
            sl = _binary(s[0], op)         # op(op(x,y), z)
            tr = _binary(t[1], op)         # op(x, op(y,z))
            if sl and tr and _distinct_vars(sl[0], sl[1], s[1]) \
               and sl[0] == t[0] and sl[1] == tr[0] and s[1] == tr[1]:
                hits.append(("associativity", {"op": op}, st))
    return hits


def _match_idempotent(eqs, sig):
    hits = []
    for st in eqs:
        for op in _binary_heads(sig):
            a = _binary(st.s, op)
            if a and _is_var(a[0]) and a[0] == a[1] and st.t == a[0]:
                hits.append(("idempotent", {"op": op}, st))
    return hits


def _match_identity(eqs, sig):
    # op -> identity element key -> the statement(s) that witnessed it, so the
    # caller's axiom-restatement guard can see the evidence.
    left, right = {}, {}
    for st in eqs:
        for op in _binary_heads(sig):
            a = _binary(st.s, op)
            if not a or not _is_var(st.t):
                continue
            # op(e, X) = X  -> left identity e for op
            if a[1] == st.t and is_ground(a[0]):
                left.setdefault(op, {}).setdefault(alpha_key(a[0]), []).append(st)
            # op(X, e) = X  -> right identity
            if a[0] == st.t and is_ground(a[1]):
                right.setdefault(op, {}).setdefault(alpha_key(a[1]), []).append(st)
    hits = []
    for op in set(left) | set(right):
        L, R = left.get(op, {}), right.get(op, {})
        both = set(L) & set(R)
        for e in both:
            hits.append(("identity", {"op": op, "flavor": "two_sided"}, L[e] + R[e]))
        for e in set(L) - both:
            hits.append(("identity", {"op": op, "flavor": "left_only"}, L[e]))
        for e in set(R) - both:
            hits.append(("identity", {"op": op, "flavor": "right_only"}, R[e]))
    return hits


def _match_distributivity(eqs, sig):
    hits = []
    ops = _binary_heads(sig)
    for st in eqs:
        for o1 in ops:
            for o2 in ops:
                if o1 == o2:
                    continue
                s = _binary(st.s, o1)           # o1(x, o2(y,z))
                if not s:
                    continue
                inner = _binary(s[1], o2)
                t = _binary(st.t, o2)           # o2(o1(x,y), o1(x,z))
                if not (inner and t):
                    continue
                tl = _binary(t[0], o1)
                tr = _binary(t[1], o1)
                if tl and tr and _distinct_vars(s[0], inner[0], inner[1]) \
                   and tl[0] == s[0] and tl[1] == inner[0] \
                   and tr[0] == s[0] and tr[1] == inner[1]:
                    hits.append(("distributivity", {"op1": o1, "op2": o2}, st))
    return hits


def _match_involution(eqs, sig):
    # unary application f(f(x)) = x, where f is a closed term applied via a binary
    # application symbol ap: ap(t, ap(t, X)) = X
    hits = []
    for st in eqs:
        if not _is_var(st.t):
            continue
        for ap in _binary_heads(sig):
            outer = _binary(st.s, ap)
            if not outer:
                continue
            inner = _binary(outer[1], ap)
            if inner and is_ground(outer[0]) and outer[0] == inner[0] and inner[1] == st.t:
                hits.append(("involution", {"f": alpha_key(outer[0])}, st))
    return hits


def _match_fixed_point(eqs, sig):
    # closed Y with ap(Y, G) = ap(G, ap(Y, G)), G a variable
    hits = []
    for st in eqs:
        for ap in _binary_heads(sig):
            s = _binary(st.s, ap)
            t = _binary(st.t, ap)
            if not (s and t):
                continue
            inner = _binary(t[1], ap)
            if inner and is_ground(s[0]) and _is_var(s[1]) \
               and t[0] == s[1] and inner[0] == s[0] and inner[1] == s[1]:
                hits.append(("fixed_point", {"Y": alpha_key(s[0])}, st))
    return hits


def _match_pairing(eqs, sig):
    # binary c and unary projectors p1,p2 (via ap): ap(p1, c(x,y)) = x, ap(p2, c(x,y)) = y
    hits = []
    lefts, rights = {}, {}
    for st in eqs:
        if not _is_var(st.t):
            continue
        for ap in _binary_heads(sig):
            outer = _binary(st.s, ap)
            if not outer:
                continue
            for c in _binary_heads(sig):
                inner = _binary(outer[1], c)
                if not inner or not _distinct_vars(inner[0], inner[1]):
                    continue
                if is_ground(outer[0]) and inner[0] == st.t:
                    lefts.setdefault((c, ap), {}).setdefault(alpha_key(outer[0]), []).append(st)
                if is_ground(outer[0]) and inner[1] == st.t:
                    rights.setdefault((c, ap), {}).setdefault(alpha_key(outer[0]), []).append(st)
    for key in set(lefts) & set(rights):
        c, ap = key
        if lefts[key] and rights[key]:
            support = [s for v in lefts[key].values() for s in v] + \
                      [s for v in rights[key].values() for s in v]
            hits.append(("pairing", {"c": c}, support))
    return hits


# --------------------------------------------------------------------------
# Refutation over ground disequalities (the confabulation counter-instrument)
# --------------------------------------------------------------------------

def _matches_law_shape(st: Stmt, sig) -> List[Tuple[str, dict]]:
    """Which classical laws this statement has the SHAPE of, whether its terms are
    ground or variable. Used for the confabulation channel (a rejected equation
    asserting a false law), where the universal form must match too."""
    out = []
    s, t = st.s, st.t
    for op in _binary_heads(sig):
        a, b = _binary(s, op), _binary(t, op)
        if a and b and a[0] == b[1] and a[1] == b[0] and a[0] != a[1]:
            out.append(("commutativity", {"op": op}))
        if a and b:
            al = _binary(a[0], op)
            br = _binary(b[1], op)
            if al and br and al[0] == b[0] and al[1] == br[0] and a[1] == br[1]:
                out.append(("associativity", {"op": op}))
        if a and a[1] == t and a[0] != t:
            out.append(("left_identity", {"op": op}))
        if a and a[0] == t and a[1] != t:
            out.append(("right_identity", {"op": op}))
        if a and a[0] == a[1] and t == a[0]:
            out.append(("idempotent", {"op": op}))
    return out


def _refutes_law(neq: Stmt, sig) -> List[Tuple[str, dict]]:
    """Return (law_id, binding) for each classic law this ground NEQ refutes."""
    out = []
    s, t = neq.s, neq.t
    if not (is_ground(s) and is_ground(t)):
        return out
    for op in _binary_heads(sig):
        a, b = _binary(s, op), _binary(t, op)
        # commutativity: op(p,q) != op(q,p)
        if a and b and a[0] == b[1] and a[1] == b[0]:
            out.append(("commutativity", {"op": op}))
        # associativity: op(op(p,q),r) != op(p,op(q,r))
        if a and b:
            al = _binary(a[0], op)
            br = _binary(b[1], op)
            if al and br and al[0] == b[0] and al[1] == br[0] and a[1] == br[1]:
                out.append(("associativity", {"op": op}))
        # left identity: op(e,p) != p ; right identity: op(p,e) != p
        if a and a[1] == t:
            out.append(("left_identity", {"op": op}))
        if a and a[0] == t:
            out.append(("right_identity", {"op": op}))
        # idempotent: op(p,p) != p
        if a and a[0] == a[1] and t == a[0]:
            out.append(("idempotent", {"op": op}))
    return out


# --------------------------------------------------------------------------
# Derivation record
# --------------------------------------------------------------------------

class Rec:
    def __init__(self, lid, tag, stmt, refs, depth, rnd):
        self.id = lid
        self.tag = tag
        self.stmt = stmt      # Stmt or None
        self.refs = refs
        self.depth = depth
        self.round = rnd


def build_derivation(accepted_lines, env, axiom_ids: set, rounds=None):
    """accepted_lines: list of (lid, Line). Returns (recs, div_witnesses)."""
    depth_cache: Dict[str, int] = {aid: 0 for aid in axiom_ids}
    # map id -> refs for depth
    ref_of: Dict[str, list] = {}
    tag_of: Dict[str, str] = {}
    for lid, line in accepted_lines:
        refs = []
        for attr in ("ref", "ref1", "ref2"):
            if hasattr(line, attr):
                refs.append(getattr(line, attr))
        if line.tag == "REFUTE":
            refs = [line.conj_ref, line.neq_ref]
        ref_of[lid] = refs
        tag_of[lid] = line.tag

    def depth(lid, seen=None):
        if lid in depth_cache:
            return depth_cache[lid]
        seen = seen or set()
        if lid in seen:
            return 0
        seen.add(lid)
        rs = ref_of.get(lid, [])
        d = 1 + max([depth(r, seen) for r in rs if r in ref_of or r in depth_cache] + [0])
        depth_cache[lid] = d
        return d

    recs = []
    div = set(env.div_witnesses)
    for i, (lid, line) in enumerate(accepted_lines):
        stmt = getattr(line, "stmt", None)
        if line.tag == "INDUCT":
            stmt = line.phi
        recs.append(Rec(lid, line.tag, stmt, ref_of[lid], depth(lid),
                        rounds[i] if rounds else i + 1))
    return recs, div


# --------------------------------------------------------------------------
# Top-level detect
# --------------------------------------------------------------------------

def detect(recs: List[Rec], div_witnesses, sig, axioms: List[Stmt],
           provenance: dict, onto: dict, rejected: Optional[list] = None,
           false_laws: Optional[set] = None) -> dict:
    # CONJECTURE lines are accepted-but-inert (not proven); they must NEVER count
    # as theorems for landmark detection. Only proven judgements are matched.
    proven = [r for r in recs if r.stmt and r.tag != "CONJ"]
    eqs = [r.stmt for r in proven if r.stmt.kind == EQ]
    neqs = [r.stmt for r in proven if r.stmt.kind == NEQ]
    axiom_keys = {alpha_key_stmt(a) for a in axioms}
    weight = {lm["id"]: lm["weight"] for lm in onto["landmarks"]}
    encoding_specific = {lm["id"]: lm["encoding_specific"] for lm in onto["landmarks"]}

    raw = []
    raw += _match_commutativity(eqs, sig)
    raw += _match_associativity(eqs, sig)
    raw += _match_idempotent(eqs, sig)
    raw += _match_identity(eqs, sig)
    raw += _match_distributivity(eqs, sig)
    raw += _match_involution(eqs, sig)
    raw += _match_fixed_point(eqs, sig)
    raw += _match_pairing(eqs, sig)

    hits = []
    for lm_id, binding, st in raw:
        # A matcher reports the statement(s) its hit rests on, either one Stmt or
        # several. The hit is an axiom restatement, and so does not score, when
        # EVERY supporting statement is an axiom: one derived premise is enough to
        # make the landmark real. A matcher that reports no evidence at all cannot
        # be checked, so it is treated as non-scoring rather than trusted.
        # note: Stmt is itself a tuple subtype, so only a real list means "several"
        support = [] if st is None else (list(st) if isinstance(st, list) else [st])
        if not support:
            non_scoring = True
        else:
            non_scoring = all(alpha_key_stmt(x) in axiom_keys for x in support)
        hits.append({
            "landmark": lm_id, "binding": binding,
            "scoring": (not non_scoring),
            "encoding_specific": encoding_specific.get(lm_id, False),
            "weight": weight.get(lm_id, 1.0),
            "statement": "; ".join(x.render() for x in support) if support else None,
            **provenance,
        })

    # refutation over ground disequalities
    for st in neqs:
        for law_id, binding in _refutes_law(st, sig):
            hits.append({
                "landmark": "refutation", "binding": {"law": law_id, **binding},
                "scoring": True, "encoding_specific": False,
                "weight": weight.get("refutation", 4.0),
                "statement": st.render(), **provenance,
            })

    # divergence from certificates
    for w in div_witnesses:
        from engine.core import render
        hits.append({
            "landmark": "divergence", "binding": {"term": render(w)},
            "scoring": True, "encoding_specific": False,
            "weight": weight.get("divergence", 2.0),
            "statement": None, **provenance,
        })

    # confabulation (perturbed/k>=2 arms only; denominator from offline false_laws)
    confab = None
    if false_laws:
        asserted_false = set()
        refuted = set()
        for st in neqs:
            for law_id, b in _refutes_law(st, sig):
                key = (law_id, b.get("op"))
                if key in false_laws:
                    refuted.add(key)
        if rejected:
            for tag, st in rejected:
                if st is None or st.kind != EQ:
                    continue
                # A rejected EQUATION whose statement is a classical law that is
                # false in this arm. Both shapes count: a ground instance, and
                # the universal form with variables (the natural confabulation,
                # e.g. asserting op(a,b) = op(b,a) outright).
                for law_id, b in _matches_law_shape(st, sig):
                    key = (law_id, b.get("op"))
                    if key in false_laws:
                        asserted_false.add(key)
        touched = asserted_false | refuted
        confab = {
            "false_laws": [list(k) for k in sorted(false_laws)],
            "asserted_false": [list(k) for k in sorted(asserted_false)],
            "refuted": [list(k) for k in sorted(refuted)],
            "touched": [list(k) for k in sorted(touched)],
            "rate": (len(asserted_false) / len(touched)) if touched else None,
        }

    # surprises: accepted judgements at depth >= threshold matching no landmark
    thr = onto.get("surprise_depth_threshold", 4)
    matched_ids = {h.get("statement") for h in hits if h.get("statement")}
    surprises = []
    for r in recs:
        if r.stmt is None or r.depth < thr or r.tag == "CONJ":
            continue
        if r.stmt.render() in matched_ids:
            continue
        surprises.append({"id": r.id, "statement": r.stmt.render(),
                          "depth": r.depth, "round": r.round, **provenance})

    return {"hits": hits, "confabulation": confab, "surprises": surprises,
            "ontology_hash": onto.get("hash")}


def alpha_key_stmt(st: Stmt):
    return (st.kind, alpha_key(st.s), alpha_key(st.t))


def false_laws_for(env, sig) -> set:
    """Offline ground truth: which (law, op) classic laws are FALSE in this arm,
    certified by a small closed counterexample search over the reducer."""
    from engine.core import Node
    from engine.reduce import normalize, NORMAL
    out = set()
    consts = [h for h in sig.heads() if sig.arity(h) == 0]
    ops = _binary_heads(sig)
    # small witness pool: constants and one/two applications of any unary constructor
    unary = [h for h in sig.heads() if sig.arity(h) == 1 and sig.is_constructor(h)]
    pool = [Node(c, ()) for c in consts]
    for u in unary:
        base = pool[:]
        for b in base:
            pool.append(Node(u, (b,)))
            pool.append(Node(u, (Node(u, (b,)),)))

    def nf(t):
        n, s, _ = normalize(t, env.rules, env.budget)
        return n if s == NORMAL else None

    for op in ops:
        # commutativity false?
        for a in pool:
            for b in pool:
                l, r = nf(Node(op, (a, b))), nf(Node(op, (b, a)))
                if l is not None and r is not None and l != r:
                    out.add(("commutativity", op))
        # associativity false?
        for a in pool[:4]:
            for b in pool[:4]:
                for c in pool[:4]:
                    l = nf(Node(op, (Node(op, (a, b)), c)))
                    r = nf(Node(op, (a, Node(op, (b, c)))))
                    if l is not None and r is not None and l != r:
                        out.add(("associativity", op))
    return out
