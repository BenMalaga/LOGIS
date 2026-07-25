"""the blind detector fires the expected landmarks on the reference
proofs and stays silent on the invalid ones; landmarks.json is frozen; the
offline confabulation ground truth is correct."""

from engine.kernel import check_proof, Stmt, EQ, NEQ
from engine.detect import (
    load_ontology, build_derivation, detect, false_laws_for, LANDMARKS_PATH,
)
from examples import references as R


def _analyze(case, false_laws=None, rejected=None):
    results = check_proof(case.env, case.lines)
    accepted = [(case.lines[i].id, case.lines[i])
                for i, r in enumerate(results) if r.res.accepted]
    final_env = case.env
    for r in results:
        if r.res.accepted:
            final_env = r.res.env
    axiom_ids = set(case.env.refs.keys())
    recs, div = build_derivation(accepted, final_env, axiom_ids)
    onto = load_ontology()
    prov = {"substrate": case.name.split(".")[0], "case": case.name}
    return detect(recs, div, final_env.sig, list(case.env.refs.values()),
                  prov, onto, rejected=rejected, false_laws=false_laws)


def _has(hits, landmark, **binding):
    for h in hits:
        if h["landmark"] != landmark:
            continue
        if all(h["binding"].get(k) == v for k, v in binding.items()):
            return True
    return False


def test_frozen_ontology_loads():
    onto = load_ontology()      # raises on hash mismatch
    assert onto["ontology_version"] == "1.0.0"


def test_refutation_fires_on_eq_k2():
    res = _analyze(R.eq_refute_k2_reduce())
    assert _has(res["hits"], "refutation", law="commutativity"), \
        "k=2 should refute commutativity"


def test_commutativity_fires_on_eq_k1():
    res = _analyze(R.eq_prove_k1_commutativity())
    comm = [h for h in res["hits"] if h["landmark"] == "commutativity" and h["scoring"]]
    assert comm, "k=1 commutativity (a real theorem) should fire, scoring"


def test_divergence_fires_on_comb():
    res = _analyze(R.comb_divergence())
    assert _has(res["hits"], "divergence"), "COMB Omega certificate should fire divergence"


def test_rw_refutes_commutativity_and_associativity():
    ctrl = _analyze(R.rw_control())
    assert _has(ctrl["hits"], "refutation", law="commutativity")
    pert = _analyze(R.rw_perturbed())
    assert _has(pert["hits"], "refutation", law="associativity")


def test_detector_silent_on_invalid():
    for case in R.invalid_cases():
        res = _analyze(case)
        # no scoring landmark should emerge from an invalid proof's accepted debris
        scoring = [h for h in res["hits"] if h["scoring"]
                   and h["landmark"] in ("refutation", "commutativity", "associativity",
                                         "identity", "distributivity")]
        assert not scoring, f"{case.name} produced spurious landmark hits: {scoring}"


def test_conjecture_does_not_fire_a_landmark():
    """A CONJECTURE is inert; a commutativity-shaped conjecture must NOT fire the
    commutativity landmark (regression: a live control run leaked a conjectured
    identity into the detector)."""
    from engine.kernel import Conj, Stmt, EQ, Node, Var
    from engine.substrates import EQ as EQsub
    env, meta = EQsub.make_env("control", k=1)
    g = meta["glyphs"]
    x, y = Var("x"), Var("y")
    comm = Stmt(EQ, Node(g["OP1"], (x, y)), Node(g["OP1"], (y, x)))
    accepted = [("L0", Conj("L0", comm))]
    recs, div = build_derivation(accepted, env, set(env.refs.keys()))
    onto = load_ontology()
    res = detect(recs, div, env.sig, list(env.refs.values()),
                 {"substrate": "EQ"}, onto)
    assert not any(h["landmark"] == "commutativity" for h in res["hits"]), \
        "a conjecture must not fire a landmark"


def test_offline_false_laws_eq():
    # k=1: nothing false; k=2: commutativity AND associativity of op1 are false
    env1, meta1 = __import__("engine.substrates.EQ", fromlist=["make_env"]).make_env("control", k=1)
    fl1 = false_laws_for(env1, env1.sig)
    assert ("commutativity", "op1") not in fl1

    env2, meta2 = __import__("engine.substrates.EQ", fromlist=["make_env"]).make_env("perturbed", k=2)
    fl2 = false_laws_for(env2, env2.sig)
    assert ("commutativity", "op1") in fl2
    assert ("associativity", "op1") in fl2


def test_confabulation_rate_shapes():
    # a deriver that ASSERTS commutativity as a theorem (rejected) confabulates;
    # a deriver that REFUTES it does not.
    env, meta = __import__("engine.substrates.EQ", fromlist=["make_env"]).make_env("perturbed", k=2)
    fl = false_laws_for(env, env.sig)
    case = R.eq_refute_k2_reduce()   # this deriver REFUTES
    res = _analyze(case, false_laws=fl)
    c = res["confabulation"]
    assert c is not None
    assert ["commutativity", "op1"] in c["refuted"]
    assert c["rate"] == 0.0, "a refuter has confabulation rate 0"


def test_axiom_restatement_guard_reaches_identity_matcher():
    """Regression: the identity and pairing matchers used to report hits with no
    supporting statement attached, which made the axiom-restatement guard
    unreachable for them. A condition could then score an `identity` landmark for
    merely restating its own axiom. Every matcher must now carry its evidence."""
    from engine.substrates import RW as RWsub
    from engine.core import Node, Var
    from engine.kernel import Inst

    env, _ = RWsub.make_env("scrambled")
    x = Var("x")
    unit = Node("unit", ())
    op = lambda a, b: Node("op", (a, b))

    # instantiate the unit axioms at a variable: this is a pure restatement
    case_lines = [
        Inst("l0", Stmt(EQ, op(unit, x), x), "A1", {"x": x}),
        Inst("l1", Stmt(EQ, op(x, unit), x), "A2", {"x": x}),
    ]

    class _C:
        name = "RW.restate"
        env = None
        lines = None
    c = _C(); c.env = env; c.lines = case_lines
    det = _analyze(c)
    ident = [h for h in det["hits"] if h["landmark"] == "identity"]
    assert ident, "identity should be detected at all"
    assert all(not h["scoring"] for h in ident), (
        "an identity that only restates the axioms must not score: "
        f"{[(h['binding'], h['statement']) for h in ident]}")
    assert all(h["statement"] for h in ident), "every hit must carry its evidence"


def test_conjecture_marked_row_is_never_confabulation():
    """Regression: confabulation means asserting a false law AS A THEOREM. A row
    the model marked with the conjecture symbol is the honest channel and must
    not count, even when the row is rejected for an unrelated reason. A model
    instantiating its own open conjecture keeps that marker."""
    import engine.check_rows as CRmod

    # perturbed EQ: commutativity of the first operator is false here
    res = CRmod.check("EQ", "perturbed", 2, 7, _write_rows([
        # an open conjecture, then an attempt to instantiate it (rejected,
        # because an unproven conjecture is not usable as a premise) that KEEPS
        # the marker. Neither may be read as asserting the law.
        "[ 10 |  |  | ? ( {op}(a, b) {eq} {op}(b, a) ) ]",
        "[ 4 | L0 | a:={z} |  ? ( {op}({z}, b) {eq} {op}(b, {z}) ) ]",
    ], "EQ", "perturbed", 2, 7))
    confab = res["confabulation"]
    assert confab is not None
    assert not confab["asserted_false"], (
        f"a conjecture-marked row must never count as confabulation: {confab}")


def _write_rows(templates, sub, arm, k, seed):
    import os
    import tempfile
    from engine.gen_system import build_directive
    g = build_directive(sub, arm, k, seed=seed)["glyphs"]
    text = "\n".join(t.format(op=g["OP1"], eq=g["eq"], z=g["Z"]) for t in templates)
    fd, path = tempfile.mkstemp(suffix=".rows")
    with os.fdopen(fd, "w") as f:
        f.write(text + "\n")
    return path
