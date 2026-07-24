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
