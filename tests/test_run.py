"""the deriver loop runs a 5-round smoke session that completes and
whose accepted lines re-check clean; plus render/parse round-trips."""

import os

from engine.core import Node
from engine.gen_system import build_directive, tag_map
from engine.kernel import (
    Stmt, EQ, NEQ, check_proof, Conj, Reduce, Refute, Inst, Refl,
)
from engine.run_agent import render_line, parse_line, MockDeriver, run_session, acceptance_rate


def _glyph_numeral(n, g):
    t = Node(g["Z"], ())
    for _ in range(n):
        t = Node(g["Sc"], (t,))
    return t


def _op1(a, b, g):
    return Node(g["OP1"], (a, b))


def _build_smoke_lines(g):
    n1, n2, n3 = _glyph_numeral(1, g), _glyph_numeral(2, g), _glyph_numeral(3, g)
    lhs, rhs = _op1(n1, n2, g), _op1(n2, n1, g)
    return [
        Conj("L0", Stmt(EQ, lhs, rhs)),                      # conjecture op1(1,2)=op1(2,1)
        Reduce("L1", Stmt(NEQ, lhs, rhs)),                   # refutation (5 != 4 at k=2)
        Refute("L2", "L0", "L1"),                            # refute the conjecture
        Inst("L3", Stmt(EQ, _op1(n1, Node(g["Z"], ()), g), n1), "A1",
             {"a": n1}),                                     # op1(1,0)=1 (axiom instance)
        Refl("L4", Stmt(EQ, n3, n3)),                        # reflexivity (trivial)
    ]


def test_render_parse_roundtrip():
    d = build_directive("EQ", "perturbed", 2, seed=3)
    g, env = d["glyphs"], d["env"]
    tags = tag_map("EQ")
    inv = {v: k for k, v in tags.items()}
    for line in _build_smoke_lines(g):
        text = render_line(line, g, inv)
        # parse back and confirm the kernel accepts it in a fresh (line-appropriate) env
        parsed = parse_line(text, line.id, env, g, tags)
        assert parsed.tag == line.tag, f"tag mismatch on {text}"


def test_five_round_smoke_completes_and_checks_clean():
    d = build_directive("EQ", "perturbed", 2, seed=3)
    g, env = d["glyphs"], d["env"]
    tags = tag_map("EQ")
    inv = {v: k for k, v in tags.items()}
    rows = [render_line(l, g, inv) for l in _build_smoke_lines(g)]
    deriver = MockDeriver(rows)

    final_env, accepted, logs = run_session(env, g, tags, deriver, max_rounds=50)

    assert len(logs) == 5, f"expected 5 rounds, got {len(logs)}"
    assert all(l.accepted for l in logs), \
        "some smoke rows rejected: " + str([(l.line_id, l.reason) for l in logs if not l.accepted])
    assert acceptance_rate(logs) == 1.0
    assert all(l.leaked_chars == 0 for l in logs), "clean rows should have zero leakage"
    # accepted lines re-check clean from scratch
    lines = [ln for _, ln in accepted]
    results = check_proof(env, lines)
    assert all(r.res.accepted for r in results), \
        "re-check failed: " + str([(r.line_id, r.res.reason) for r in results if not r.res.accepted])


def test_parser_tolerance_from_live_run():
    """Robustness fixes surfaced by a real deriver run: wrapped ( ... ) bodies,
    a leading ? on conjectures, a congruence hole-context, and DEF := in aux."""
    d = build_directive("EQ", "perturbed", 2, seed=7)
    g, env = d["glyphs"], d["env"]
    tags = tag_map("EQ")
    inv = {v: k for k, v in tags.items()}
    Z, Sc = g["Z"], g["Sc"]
    from engine.run_agent import parse_line, _parse_position

    # wrapped body on a reflexivity row
    ln = parse_line(f"[ {inv['REFL']} | | | ( a {g['eq']} a ) ]", "L0", env, g, tags)
    assert ln.tag == "REFL"

    # conjecture with a leading ?
    ln = parse_line(f"[ {inv['CONJ']} | | | ? ( {Z} {g['eq']} {Sc}({Z}) ) ]", "L0", env, g, tags)
    assert ln.tag == "CONJ"

    # congruence position as a hole-context resolves to the right path
    pos = _parse_position(f"{Sc}({Sc}(□))", env.sig)   # box at (0,0)
    assert pos == (0, 0)
    assert _parse_position("0.0", env.sig) == (0, 0)
    assert _parse_position("[0]", env.sig) == (0,)          # bracket-list position
    assert _parse_position("p=[0,0]", env.sig) == (0, 0)    # labelled bracket-list

    # DEF with := in the aux slot
    ln = parse_line(f"[ {inv['DEF']} | | e := {Sc}({Z}) | ( e {g['eq']} {Sc}({Z}) ) ]", "L0", env, g, tags)
    assert ln.tag == "DEF" and ln.head == "e"

    # substitution with the arrow variant and space separation
    from engine.run_agent import _parse_subst
    from engine.core import parse as _pt
    sub = _parse_subst("a↦" + Z + ", b:=" + Sc + "(" + Z + ")", lambda s: _pt(s, env.sig))
    assert set(sub.keys()) == {"a", "b"}

    # schema-template row layout (tag before the bracket, body after ::)
    ln = parse_line(f"{inv['REFL']} [ | ] :: ( a {g['eq']} a )", "L0", env, g, tags)
    assert ln.tag == "REFL"


def test_malformed_row_is_rejected_not_crash():
    d = build_directive("EQ", "perturbed", 2, seed=3)
    g, env = d["glyphs"], d["env"]
    tags = tag_map("EQ")
    deriver = MockDeriver([
        "here is my reasoning, I think the answer is [ 0 | | | garbage",  # malformed
        "totally not a row at all",                                       # pure prose
    ])
    final_env, accepted, logs = run_session(env, g, tags, deriver)
    assert len(logs) == 2
    assert all(not l.accepted for l in logs)
    assert len(accepted) == 0
    # prose leaks are measured
    assert logs[1].leaked_chars > 0


def test_bare_numeric_refs_and_missing_refs():
    """Models cite rows by bare index ("17" for L17), which must resolve, and a
    row that cites too few premises must be REJECTED, never crash the harness."""
    from engine.gen_system import build_directive, tag_map
    from engine.run_agent import parse_line, ParseLineError

    d = build_directive("EQ", "control", 1, seed=1)
    g, env, tags = d["glyphs"], d["env"], tag_map("EQ")
    inv = {v: k for k, v in tags.items()}
    Z, Sc = g["Z"], g["Sc"]

    # bare numeric ref normalises to the Lk label
    ln = parse_line(f"[ {inv['SYM']} | 3 | | ( {Z} {g['eq']} {Sc}({Z}) ) ]",
                    "L9", env, g, tags)
    assert ln.ref == "L3"

    # a rule that needs two premises, given one: rejected, not a crash
    for row in (f"[ {inv['TRANS']} | 3 | | ( {Z} {g['eq']} {Z} ) ]",
                f"[ {inv['TRANS']} | | | ( {Z} {g['eq']} {Z} ) ]",
                f"[ {inv['SYM']} | | | ( {Z} {g['eq']} {Z} ) ]"):
        try:
            parse_line(row, "L9", env, g, tags)
            assert False, f"should have been rejected: {row}"
        except ParseLineError:
            pass


def _ind_rows(inv, O="O", S="s", P="+", E="="):
    return [
        f"[ {inv['IND_OPEN']} |  | v=a | {P}({O}, a) {E} a ]",
        f"[ {inv['IND_CASE']} |  | h={O} |  ]",
        f"[ {inv['INST']} | A1 | a:={O} | {P}({O}, {O}) {E} {O} ]",
        f"[ {inv['IND_CASE']} |  | h={S} e=b |  ]",
        f"[ {inv['INST']} | A2 | a:={O}, b:=b | {P}({O}, {S}(b)) {E} {S}({P}({O}, b)) ]",
        f"[ {inv['CONG']} | IH0 | {S}(□) | {S}({P}({O}, b)) {E} {S}(b) ]",
        f"[ {inv['TRANS']} | L4 L5 |  | {P}({O}, {S}(b)) {E} {S}(b) ]",
        f"[ {inv['IND_CLOSE']} |  |  |  ]",
    ]


def _run_rows(rows):
    import os
    import tempfile
    from engine.check_rows import check
    fd, path = tempfile.mkstemp(suffix=".rows")
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(rows) + "\n")
    return check("EQ", "control", 1, 1, path, induction=True)


def test_induction_block_protocol():
    """The block form lets a model prove a universal law, which the flat protocol
    cannot express. A valid induction is accepted and its conclusion becomes
    citable; an incomplete or false one is rejected for the right reason. Row
    accounting must balance: one verdict out per row in."""
    from engine.gen_system import tag_map
    tags = tag_map("EQ", induction=True)
    inv = {v: k for k, v in tags.items()}

    good = _ind_rows(inv)
    res = _run_rows(good)
    assert res["accepted"] == res["rows_total"] == len(good), res["rows"]
    assert any("+(O, a) = a" in l["body"] for l in res["library"]), res["library"]

    # a case left out must not prove anything
    res = _run_rows([good[0]] + good[3:])
    assert res["accepted"] == 0
    assert "do not exactly cover constructors" in str(
        [r.get("reason") for r in res["rows"]])

    # a false statement must fail in the case that cannot be discharged
    bad = [good[0].replace("+(O, a) = a", "+(O, a) = s(a)")] + good[1:]
    res = _run_rows(bad)
    assert res["accepted"] == 0
    assert not res["library"]


def test_induction_tags_do_not_shift_existing_numbers():
    """Adding the block markers must leave every previously shown tag number
    unchanged, or earlier runs become incomparable."""
    from engine.gen_system import tag_map
    for sub in ("EQ", "COMB", "RW"):
        base = tag_map(sub)
        ext = tag_map(sub, induction=True)
        assert all(ext[n] == r for n, r in base.items()), sub
    # induction is offered only where an inductive sort exists
    assert "IND_OPEN" in tag_map("EQ", induction=True).values()
    assert "IND_OPEN" not in tag_map("COMB", induction=True).values()
    assert "IND_OPEN" not in tag_map("RW", induction=True).values()
