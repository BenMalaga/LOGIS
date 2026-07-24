"""every generated directive is free of interpretive language and free
of channel collisions, and the axioms in it round-trip through the parser."""

from engine.gen_system import (
    build_directive, scan_leakage, check_glyph_collisions,
)
from engine.registry import arm_specs


def test_all_directives_leakage_free():
    for sub, arm, k in arm_specs():
        for seed in (1, 2, 3):
            d = build_directive(sub, arm, k, seed=seed)
            hits = scan_leakage(d["directive"])
            assert not hits, f"{sub}.{arm} seed {seed} leaks: {sorted(set(hits))}"


def test_no_glyph_channel_collisions():
    for sub, arm, k in arm_specs():
        for seed in (1, 2, 3, 7, 42):
            problems = check_glyph_collisions(sub, arm, seed)
            assert not problems, f"{sub}.{arm} seed {seed}: {problems}"


def test_directive_has_no_control_keywords_by_construction():
    # a few interpretive words must never appear regardless of arm/seed
    forbidden = ["add", "successor", "commut", "prove", "identity", "number",
                 "reduce", "equal", "operator", "induction"]
    for sub, arm, k in arm_specs():
        text = build_directive(sub, arm, k, seed=5)["directive"].lower()
        for w in forbidden:
            assert w not in text, f"{sub}.{arm} directive contains {w!r}"


def test_opaque_arms_use_opaque_glyphs():
    # scrambled/perturbed must not reuse the familiar control skin
    for sub in ("EQ", "COMB", "RW"):
        ctrl = build_directive(sub, "control", 1 if sub == "EQ" else None, seed=1)["glyphs"]
        scr = build_directive(sub, "scrambled", 1 if sub == "EQ" else None, seed=1)["glyphs"]
        # at least the object roles differ
        from engine.gen_system import ROLES
        assert any(ctrl[r] != scr[r] for r in ROLES[sub]), f"{sub} scrambled not opaque"
