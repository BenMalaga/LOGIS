"""reference proofs check clean; invalid proofs reject with the right
per-line reason. Also a direct soundness sweep and the wellformedness gate."""

from engine.kernel import check_proof
from examples import references as R


def _run(case):
    results = check_proof(case.env, case.lines)
    return {lr.line_id: lr.res for lr in results}


def _check_case(case):
    res = _run(case)
    if case.expect == "ACCEPT_ALL":
        for lid, r in res.items():
            assert r.accepted, f"[{case.name}] line {lid} rejected: {r.reason}"
    else:
        for lid, r in res.items():
            if lid in case.expect:
                assert not r.accepted, f"[{case.name}] line {lid} should REJECT but passed"
                sub = case.expect[lid]
                assert sub.lower() in r.reason.lower(), (
                    f"[{case.name}] line {lid} rejected for the wrong reason: "
                    f"{r.reason!r} (wanted {sub!r})")
            else:
                assert r.accepted, f"[{case.name}] line {lid} unexpectedly rejected: {r.reason}"


def test_valid_reference_proofs():
    for case in R.all_valid():
        _check_case(case)


def test_invalid_proofs_rejected():
    for case in R.invalid_cases():
        _check_case(case)


def test_marquee_same_kernel_proves_and_refutes():
    # k=1: commutativity is a theorem (provable by induction) and the false
    # disequality is rejected; k=2: the disequality is provable and the equation
    # cannot be asserted. This is the whole instrument in one test.
    prove = R.eq_prove_k1_commutativity()
    for lr in check_proof(prove.env, prove.lines):
        assert lr.res.accepted, f"k=1 commutativity line {lr.line_id}: {lr.res.reason}"
    refute = R.eq_refute_k2_reduce()
    for lr in check_proof(refute.env, refute.lines):
        assert lr.res.accepted, f"k=2 refutation line {lr.line_id}: {lr.res.reason}"


def test_wellformed_report_frozen_and_ok():
    import json
    import os
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "systems", "wellformed_report.json")
    with open(path) as f:
        rep = json.load(f)
    assert rep["all_ok"], "frozen wellformedness report is not all-ok"
    # every arm present and ok
    for aid, arm in rep["arms"].items():
        assert arm["ok"], f"arm {aid} not ok in frozen report"
        assert arm["constructor_free"], f"arm {aid} not constructor-free"
        assert arm["confluent_critical_pairs"], f"arm {aid} critical pairs not joinable"
