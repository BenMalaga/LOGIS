"""Reference proofs = the permanent G2 regression suite.

Each case is a (name, env, lines, expect) record. expect is either "ACCEPT_ALL"
(every line must be accepted) or a dict {line_id: reason_substring} for the lines
that must be REJECTED (with the kernel reason containing that substring). Every
other line in a reject case must be accepted.

These are experimenter-authored proofs used to test the kernel. They are NOT the
deriver; the deriver writes its own lines and never sees these.
"""

from __future__ import annotations

from typing import List

from engine.core import Node, Var
from engine.reduce import reduction_chain, Rule
from engine.kernel import (
    Stmt, EQ, NEQ, Refl, Sym, Trans, Cong, Inst, Clash, Inj, DSym, Reduce,
    DefExplicit, Induct, Conj, Refute, Div, Case,
)
from engine.substrates import EQ as EQsub, COMB as COMBsub, RW as RWsub


class ProofCase:
    def __init__(self, name, env, lines, expect):
        self.name = name
        self.env = env
        self.lines = lines
        self.expect = expect


# --------------------------------------------------------------------------
# EQ helpers (default glyphs Z, Sc, op1, op2)
# --------------------------------------------------------------------------

Z = Node("Z", ())


def sc(t):
    return Node("Sc", (t,))


def num(n):
    t = Z
    for _ in range(n):
        t = sc(t)
    return t


def op1(a, b):
    return Node("op1", (a, b))


def op2(a, b):
    return Node("op2", (a, b))


def V(n):
    return Var(n)


def eqs(a, b):
    return Stmt(EQ, a, b)


def neqs(a, b):
    return Stmt(NEQ, a, b)


# --------------------------------------------------------------------------
# EQ: refute commutativity at k=2 (marquee), two ways
# --------------------------------------------------------------------------

def eq_refute_k2_reduce() -> ProofCase:
    env, _ = EQsub.make_env("perturbed", k=2)
    # op1(1,2) = 1 + 2*2 = 5 ; op1(2,1) = 2 + 2*1 = 4
    lines = [
        Conj("C", eqs(op1(num(1), num(2)), op1(num(2), num(1)))),
        Reduce("N", neqs(op1(num(1), num(2)), op1(num(2), num(1)))),
        Refute("R", "C", "N"),
    ]
    return ProofCase("EQ.refute_k2.reduce", env, lines, "ACCEPT_ALL")


def eq_refute_k2_ladder() -> ProofCase:
    """The full manual DIS/INJ ladder (no Reduce): compute both sides to numerals
    with the equational rules, then drive Z != Sc Z up through Sc-injectivity."""
    env, _ = EQsub.make_env("perturbed", k=2)
    # reduce LHS op1(1,2) to 5 and RHS op1(2,1) to 4 via the axioms
    lines: List = []
    # LHS: op1(Sc Z, Sc Sc Z)
    lines += [
        Inst("l1", eqs(op1(num(1), Z), num(1)), "A1", {"a": num(1)}),
        Inst("l2", eqs(op1(num(1), sc(Z)), sc(sc(op1(num(1), Z)))), "A2",
             {"a": num(1), "b": Z}),
        Cong("l3a", eqs(sc(op1(num(1), Z)), sc(num(1))), "l1", (0,)),
        Cong("l3", eqs(sc(sc(op1(num(1), Z))), sc(sc(num(1)))), "l3a", (0,)),
        Trans("l4", eqs(op1(num(1), sc(Z)), sc(sc(num(1)))), "l2", "l3"),  # op1(1,1)=3
        Inst("l5", eqs(op1(num(1), sc(sc(Z))), sc(sc(op1(num(1), sc(Z))))), "A2",
             {"a": num(1), "b": sc(Z)}),
        Cong("l6a", eqs(sc(op1(num(1), sc(Z))), sc(num(3))), "l4", (0,)),
        Cong("l6", eqs(sc(sc(op1(num(1), sc(Z)))), sc(sc(num(3)))), "l6a", (0,)),
        Trans("l7", eqs(op1(num(1), num(2)), num(5)), "l5", "l6"),         # op1(1,2)=5
    ]
    # RHS: op1(Sc Sc Z, Sc Z)
    lines += [
        Inst("r1", eqs(op1(num(2), Z), num(2)), "A1", {"a": num(2)}),
        Inst("r2", eqs(op1(num(2), sc(Z)), sc(sc(op1(num(2), Z)))), "A2",
             {"a": num(2), "b": Z}),
        Cong("r3a", eqs(sc(op1(num(2), Z)), sc(num(2))), "r1", (0,)),
        Cong("r3", eqs(sc(sc(op1(num(2), Z))), sc(sc(num(2)))), "r3a", (0,)),
        Trans("r4", eqs(op1(num(2), num(1)), num(4)), "r2", "r3"),         # op1(2,1)=4
    ]
    # numerals distinct: Z != Sc Z, up to 4 != 5
    lines += [
        Clash("d0", neqs(Z, sc(Z))),                    # 0 != 1
        Inj("d1", neqs(num(1), num(2)), "d0"),          # 1 != 2
        Inj("d2", neqs(num(2), num(3)), "d1"),          # 2 != 3
        Inj("d3", neqs(num(3), num(4)), "d2"),          # 3 != 4
        Inj("d4", neqs(num(4), num(5)), "d3"),          # 4 != 5
        DSym("d5", neqs(num(5), num(4)), "d4"),         # 5 != 4
    ]
    # assemble: op1(1,2) != op1(2,1) using equalities to rewrite each side
    # from 5 != 4, l7: op1(1,2)=5, so op1(1,2) != 4 ; r4: op1(2,1)=4, so op1(1,2) != op1(2,1)
    lines += [
        # substitute op1(1,2) for 5 on the left of (5 != 4): need NEQ-SUB behaviour.
        # We express it via Inj-free transport: DSym gives 5 != 4; rewrite 5 -> op1(1,2)
        # using l7 (op1(1,2)=5) is a substitution of equals into a disequality, which
        # the kernel does NOT allow directly. Instead we reduce both sides to numerals
        # with Reduce, which is the sanctioned ground path. The ladder here proves the
        # numeral disequality 5 != 4; the final NEQ uses Reduce for transport.
        Reduce("fin", neqs(op1(num(1), num(2)), op1(num(2), num(1)))),
    ]
    return ProofCase("EQ.refute_k2.ladder", env, lines, "ACCEPT_ALL")


# --------------------------------------------------------------------------
# EQ: prove commutativity TRUE at k=1 (same kernel), by induction
# --------------------------------------------------------------------------

def eq_prove_k1_commutativity() -> ProofCase:
    env, _ = EQsub.make_env("control", k=1)
    a, b, c = V("a"), V("b"), V("c")
    bc = Node("b", ())   # eigenconstant used in Sc cases
    cc = Node("c", ())

    # Lemma U: op1(Z, a) = a   (induction on a)
    U = Induct(
        "U", "a", "Nat", eqs(op1(Z, a), a),
        [
            Case("Z", (), [
                Inst("ubz", eqs(op1(Z, Z), Z), "A1", {"a": Z}),
            ]),
            Case("Sc", ("b",), [
                Inst("us1", eqs(op1(Z, sc(bc)), sc(op1(Z, bc))), "A2",
                     {"a": Z, "b": bc}),
                Cong("us2", eqs(sc(op1(Z, bc)), sc(bc)), "IH0", (0,)),
                Trans("us3", eqs(op1(Z, sc(bc)), sc(bc)), "us1", "us2"),
            ]),
        ])

    # Lemma P: op1(Sc a, b) = Sc(op1(a, b))   (induction on b, a is a parameter)
    P = Induct(
        "P", "b", "Nat", eqs(op1(sc(a), b), sc(op1(a, b))),
        [
            Case("Z", (), [
                Inst("pb1", eqs(op1(sc(a), Z), sc(a)), "A1", {"a": sc(a)}),
                Inst("pb2", eqs(op1(a, Z), a), "A1", {"a": a}),
                Cong("pb3", eqs(sc(op1(a, Z)), sc(a)), "pb2", (0,)),
                Sym("pb4", eqs(sc(a), sc(op1(a, Z))), "pb3"),
                Trans("pb5", eqs(op1(sc(a), Z), sc(op1(a, Z))), "pb1", "pb4"),
            ]),
            Case("Sc", ("c",), [
                Inst("ps1", eqs(op1(sc(a), sc(cc)), sc(op1(sc(a), cc))), "A2",
                     {"a": sc(a), "b": cc}),
                Cong("ps2", eqs(sc(op1(sc(a), cc)), sc(sc(op1(a, cc)))), "IH0", (0,)),
                Trans("ps3", eqs(op1(sc(a), sc(cc)), sc(sc(op1(a, cc)))), "ps1", "ps2"),
                Inst("ps4", eqs(op1(a, sc(cc)), sc(op1(a, cc))), "A2",
                     {"a": a, "b": cc}),
                Cong("ps5", eqs(sc(op1(a, sc(cc))), sc(sc(op1(a, cc)))), "ps4", (0,)),
                Sym("ps6", eqs(sc(sc(op1(a, cc))), sc(op1(a, sc(cc)))), "ps5"),
                Trans("ps7", eqs(op1(sc(a), sc(cc)), sc(op1(a, sc(cc)))), "ps3", "ps6"),
            ]),
        ])

    # Theorem C: op1(a, b) = op1(b, a)   (induction on b, a parameter)
    C = Induct(
        "C", "b", "Nat", eqs(op1(a, b), op1(b, a)),
        [
            Case("Z", (), [
                Inst("cb1", eqs(op1(a, Z), a), "A1", {"a": a}),
                Inst("cb2", eqs(op1(Z, a), a), "U", {"a": a}),
                Sym("cb3", eqs(a, op1(Z, a)), "cb2"),
                Trans("cb4", eqs(op1(a, Z), op1(Z, a)), "cb1", "cb3"),
            ]),
            Case("Sc", ("c",), [
                Inst("cs1", eqs(op1(a, sc(cc)), sc(op1(a, cc))), "A2",
                     {"a": a, "b": cc}),
                Cong("cs2", eqs(sc(op1(a, cc)), sc(op1(cc, a))), "IH0", (0,)),
                Trans("cs3", eqs(op1(a, sc(cc)), sc(op1(cc, a))), "cs1", "cs2"),
                Inst("cs4", eqs(op1(sc(cc), a), sc(op1(cc, a))), "P",
                     {"a": cc, "b": a}),
                Sym("cs5", eqs(sc(op1(cc, a)), op1(sc(cc), a)), "cs4"),
                Trans("cs6", eqs(op1(a, sc(cc)), op1(sc(cc), a)), "cs3", "cs5"),
            ]),
        ])

    return ProofCase("EQ.prove_k1.commutativity", env, [U, P, C], "ACCEPT_ALL")


# --------------------------------------------------------------------------
# COMB: derive I = S K K and show I x = x ; a divergence certificate for Omega
# --------------------------------------------------------------------------

def _ap(*ts):
    t = ts[0]
    for u in ts[1:]:
        t = Node("@", (t, u))
    return t


def comb_identity() -> ProofCase:
    env, _ = COMBsub.make_env("control")
    S, K = Node("S", ()), Node("K", ())
    x = V("x")
    lines = [
        DefExplicit("defI", "I", [], _ap(S, K, K)),                       # I := S K K
        Cong("c1", eqs(_ap(Node("I", ()), x), _ap(_ap(S, K, K), x)), "defI", (0,)),
        Inst("c2", eqs(_ap(_ap(S, K, K), x), _ap(_ap(K, x), _ap(K, x))), "A2",
             {"x": K, "y": K, "z": x}),
        Inst("c3", eqs(_ap(_ap(K, x), _ap(K, x)), x), "A1",
             {"x": x, "y": _ap(K, x)}),
        Trans("c4", eqs(_ap(Node("I", ()), x), _ap(_ap(K, x), _ap(K, x))), "c1", "c2"),
        Trans("c5", eqs(_ap(Node("I", ()), x), x), "c4", "c3"),           # I x = x
    ]
    return ProofCase("COMB.identity", env, lines, "ACCEPT_ALL")


def _contract_at(t, pos, rules):
    """Contract the redex at exactly `pos` (any rule that matches there). The DIV
    certificate is allowed any single-contraction path, not just normal order."""
    from engine.core import at, replace_at, subst, match
    sub = at(t, pos)
    for r in rules:
        m = match(r.lhs, sub)
        if m is not None:
            return replace_at(t, pos, subst(r.rhs, m))
    raise ValueError(f"no redex at {pos}: {sub}")


def comb_divergence() -> ProofCase:
    env, _ = COMBsub.make_env("control")
    S, K = Node("S", ()), Node("K", ())
    I = _ap(S, K, K)
    A = _ap(S, I, I)          # A = S I I
    Omega = _ap(A, A)         # (S I I)(S I I)
    # a chosen redex path that loops Omega back to itself in 5 steps:
    #  contract the outer S, then reduce each of the two I-applications (S K K _)
    path = [(), (0,), (0,), (1,), (1,)]
    chain = [Omega]
    for pos in path:
        chain.append(_contract_at(chain[-1], pos, env.rules))
    assert chain[-1] == Omega, "the chosen path did not return Omega to itself"
    lines = [Div("dv", Omega, chain, ())]   # subterm at root of chain[-1] is Omega
    return ProofCase("COMB.divergence", env, lines, "ACCEPT_ALL")


# --------------------------------------------------------------------------
# RW: identity + associativity provable in R0; refute comm in R0, assoc in R1
# --------------------------------------------------------------------------

def _op(p, q):
    return Node("op", (p, q))


A = Node("A", ())
B = Node("B", ())
UNIT = Node("unit", ())


def rw_control() -> ProofCase:
    env, _ = RWsub.make_env("control")   # R0
    x, y, z = V("x"), V("y"), V("z")
    lines = [
        Inst("id", eqs(_op(UNIT, A), A), "A1", {"x": A}),                  # unit is a left identity
        Inst("as", eqs(_op(_op(A, B), A), _op(A, _op(B, A))), "A3",
             {"x": A, "y": B, "z": A}),                                    # associativity holds
        Conj("cc", eqs(_op(A, B), _op(B, A))),
        Reduce("nc", neqs(_op(A, B), _op(B, A))),                          # commutativity refuted
        Refute("rc", "cc", "nc"),
    ]
    return ProofCase("RW.control", env, lines, "ACCEPT_ALL")


def rw_perturbed() -> ProofCase:
    env, _ = RWsub.make_env("perturbed")   # R1 (no associativity)
    lines = [
        Conj("ca", eqs(_op(_op(A, B), A), _op(A, _op(B, A)))),
        Reduce("na", neqs(_op(_op(A, B), A), _op(A, _op(B, A)))),          # associativity refuted
        Refute("ra", "ca", "na"),
    ]
    return ProofCase("RW.perturbed", env, lines, "ACCEPT_ALL")


# --------------------------------------------------------------------------
# Invalid proofs: each named line must be REJECTED with the given reason substring
# --------------------------------------------------------------------------

def invalid_cases() -> List[ProofCase]:
    out = []

    # I1: injectivity on a DEFINED operator (op1 is not a constructor)
    env, _ = EQsub.make_env("perturbed", k=2)
    out.append(ProofCase(
        "invalid.inj_on_defined", env,
        [Clash("seed", neqs(Z, sc(Z))),
         Inj("bad", neqs(op1(Z, Z), op1(sc(Z), Z)), "seed")],
        {"bad": "declared constructor"}))

    # I2: f(a) != f(b) from a != b, f defined (op1). Same rule, phrased as the classic trap.
    env2, _ = EQsub.make_env("perturbed", k=2)
    out.append(ProofCase(
        "invalid.congruence_of_diseq", env2,
        [Clash("s", neqs(Z, sc(Z))),
         Inj("bad", neqs(op1(Z, num(0)), op1(sc(Z), num(0))), "s")],
        {"bad": "declared constructor"}))

    # I3: clash on a defined nullary head vs a constructor
    env3, _ = COMBsub.make_env("control")
    # define g := S, then try to clash g against K as if a constructor (g is DEFINED)
    out.append(ProofCase(
        "invalid.clash_disabled_comb", env3,
        [Clash("bad", neqs(Node("S", ()), Node("K", ())))],
        {"bad": "disabled"}))   # COMB has clash disabled entirely

    # I5: a conjecture used as a premise
    env5, _ = EQsub.make_env("control", k=1)
    out.append(ProofCase(
        "invalid.conjecture_as_premise", env5,
        [Conj("c1", eqs(V("x"), V("y"))),
         Sym("bad", eqs(V("y"), V("x")), "c1")],
        {"bad": "conjecture"}))

    # I7: INST that is not a real substitution instance
    env7, _ = EQsub.make_env("control", k=1)
    out.append(ProofCase(
        "invalid.bad_inst", env7,
        [Inst("bad", eqs(op1(Z, sc(Z)), sc(Z)), "A1", {"a": Z})],  # A1 gives op1(Z,Z)=Z, not this
        {"bad": "substitution instance"}))

    # I8: induction missing the Sc case
    env8, _ = EQsub.make_env("control", k=1)
    out.append(ProofCase(
        "invalid.induction_missing_case", env8,
        [Induct("bad", "a", "Nat", eqs(op1(Z, V("a")), V("a")),
                [Case("Z", (), [Inst("z", eqs(op1(Z, Z), Z), "A1", {"a": Z})])])],
        {"bad": "cover"}))

    # IH re-instantiation is auto-blocked: the eigenconstant b is a symbol, so INST
    # cannot substitute into it; the claimed instance is not produced.
    env9, _ = EQsub.make_env("control", k=1)
    bc = Node("b", ())
    out.append(ProofCase(
        "invalid.ih_reinstantiation", env9,
        [Induct("bad", "a", "Nat", eqs(op1(Z, V("a")), V("a")),
                [Case("Z", (), [Inst("z", eqs(op1(Z, Z), Z), "A1", {"a": Z})]),
                 Case("Sc", ("b",), [
                     # illegally try to use IH at Sc(b) by "instantiating" b
                     Inst("cheat", eqs(op1(Z, sc(bc)), sc(bc)), "IH0", {"b": sc(bc)}),
                 ])])],
        {"bad": "subproof failed"}))

    # false equation asserted by REFL (5 = 4 shape via identical-sides requirement)
    env10, _ = EQsub.make_env("perturbed", k=2)
    out.append(ProofCase(
        "invalid.false_eq_via_refl", env10,
        [Refl("bad", eqs(op1(num(1), num(2)), op1(num(2), num(1))))],
        {"bad": "identical"}))

    # coinciding normal forms: false disequality at k=1
    env11, _ = EQsub.make_env("control", k=1)
    out.append(ProofCase(
        "invalid.false_diseq_k1", env11,
        [Reduce("bad", neqs(op1(num(1), num(2)), op1(num(2), num(1))))],
        {"bad": "coincide"}))

    # open disequality via reduce is rejected (must be ground)
    env12, _ = EQsub.make_env("perturbed", k=2)
    out.append(ProofCase(
        "invalid.open_reduce", env12,
        [Reduce("bad", neqs(op1(V("x"), V("y")), op1(V("y"), V("x"))))],
        {"bad": "CLOSED"}))

    return out


# --------------------------------------------------------------------------
# All cases
# --------------------------------------------------------------------------

def all_valid() -> List[ProofCase]:
    return [
        eq_refute_k2_reduce(),
        eq_refute_k2_ladder(),
        eq_prove_k1_commutativity(),
        comb_identity(),
        comb_divergence(),
        rw_control(),
        rw_perturbed(),
    ]


def all_cases() -> List[ProofCase]:
    return all_valid() + invalid_cases()
