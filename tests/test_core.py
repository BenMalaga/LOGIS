"""G1 property tests for engine.core.

Property: parse-then-print is identity; substitution commutes with matching.
Runnable with `python3 tests/run.py` or under pytest.
"""
import random

from engine.core import (
    Signature, Var, Node, parse, render, subst, match, free_vars, is_ground,
    size, positions, at, replace_at, alpha_key, tokenize, ParseError,
    CONSTRUCTOR, DEFINED,
)

# A small mixed-arity, mixed-glyph signature for generation.
SIG = Signature({
    "Z": (0, CONSTRUCTOR),
    "Sc": (1, CONSTRUCTOR),
    "op1": (2, DEFINED),
    "op2": (2, DEFINED),
    "at": (2, CONSTRUCTOR),   # a binary constructor (COMB-style application)
    "S": (0, DEFINED),
    "K": (0, DEFINED),
})
VARS = ["a", "b", "c", "x", "y", "z"]


def gen_term(rng, depth):
    """Random term over SIG for property tests."""
    if depth <= 0 or rng.random() < 0.35:
        # leaf: a variable or a nullary symbol
        if rng.random() < 0.5:
            return Var(rng.choice(VARS))
        return Node(rng.choice(["Z", "S", "K"]), ())
    head = rng.choice(["Sc", "op1", "op2", "at", "Z", "S"])
    ar = SIG.arity(head)
    return Node(head, tuple(gen_term(rng, depth - 1) for _ in range(ar)))


def test_tokenize_basic():
    assert tokenize("op1(a, Sc(b))") == ["op1", "(", "a", ",", "Sc", "(", "b", ")", ")"]
    assert tokenize("  Z ") == ["Z"]
    assert tokenize("at(at(S,x),y)") == [
        "at", "(", "at", "(", "S", ",", "x", ")", ",", "y", ")"]


def test_parse_render_roundtrip():
    rng = random.Random(20260724)
    for _ in range(5000):
        t = gen_term(rng, 5)
        s = render(t)
        t2 = parse(s, SIG)
        assert t2 == t, f"roundtrip broke: {s!r} -> {t2!r} != {t!r}"
        # printing is deterministic and idempotent
        assert render(t2) == s


def test_parse_arity_and_var_detection():
    # Sc is arity 1: bare use is an error.
    try:
        parse("Sc", SIG)
        assert False, "expected ParseError for bare unary symbol"
    except ParseError:
        pass
    # unknown identifier is a variable
    t = parse("foo", SIG)
    assert t == Var("foo")
    # too many args
    try:
        parse("Sc(a, b)", SIG)
        assert False, "expected arity error"
    except ParseError:
        pass
    # applying an unknown symbol is an error (only known symbols take args)
    try:
        parse("foo(a)", SIG)
        assert False, "expected unknown-symbol error"
    except ParseError:
        pass


def test_subst_commutes_with_match():
    """The G1 property: for any pattern p and any grounding substitution g,
    match(p, subst(p, g)) returns m with subst(p, m) == subst(p, g)."""
    rng = random.Random(11)
    for _ in range(5000):
        p = gen_term(rng, 4)
        pv = list(free_vars(p))
        # build a substitution over p's variables to random (possibly open) terms
        g = {v: gen_term(rng, 3) for v in pv}
        target = subst(p, g)
        m = match(p, target)
        assert m is not None, f"match failed on its own instance: {render(p)}"
        assert subst(p, m) == target


def test_match_rejects_and_binds_consistently():
    # inconsistent binding fails: pattern op1(x, x) cannot match op1(Z, S)
    p = parse("op1(x, x)", SIG)
    assert match(p, parse("op1(Z, S)", SIG)) is None
    assert match(p, parse("op1(Z, Z)", SIG)) == {"x": Node("Z", ())}
    # head mismatch fails
    assert match(parse("Sc(x)", SIG), parse("Z", SIG)) is None


def test_free_vars_ground_size():
    t = parse("op1(a, Sc(Z))", SIG)
    assert free_vars(t) == {"a"}
    assert not is_ground(t)
    assert is_ground(parse("op1(Z, Sc(Z))", SIG))
    assert size(parse("Sc(Sc(Z))", SIG)) == 3  # Sc, Sc, Z
    assert size(parse("Z", SIG)) == 1


def test_positions_at_replace():
    t = parse("op1(Sc(Z), Sc(a))", SIG)
    ps = list(positions(t))
    assert () in ps
    assert (0,) in ps and (0, 0) in ps
    assert at(t, (0, 0)) == Node("Z", ())
    assert at(t, (1, 0)) == Var("a")
    # replace the Z at (0,0) with S
    t2 = replace_at(t, (0, 0), Node("S", ()))
    assert render(t2) == "op1(Sc(S), Sc(a))"
    # replacing at root replaces the whole term
    assert replace_at(t, (), Var("q")) == Var("q")


def test_alpha_key():
    a = parse("op1(x, Sc(y))", SIG)
    b = parse("op1(p, Sc(q))", SIG)
    c = parse("op1(x, Sc(x))", SIG)
    assert alpha_key(a) == alpha_key(b)     # same shape, different var names
    assert alpha_key(a) != alpha_key(c)     # y vs x reuse distinguishes them


def test_immutability_and_hashing():
    t = parse("Sc(Z)", SIG)
    try:
        object.__setattr__  # sanity
        t.head = "op1"  # type: ignore
        assert False, "term should be immutable"
    except AttributeError:
        pass
    # usable as dict/set keys
    s = {parse("Sc(Z)", SIG), parse("Sc(Z)", SIG), parse("Z", SIG)}
    assert len(s) == 2
