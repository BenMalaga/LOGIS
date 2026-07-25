"""arm generator: axioms + the opaque symbol-only deriver directive.

Produces, for a given (substrate, arm, k, seed):
- a glyph map (familiar for control, opaque and seeded for scrambled/perturbed),
- the kernel Env (via the substrate module, using those glyphs),
- the deriver-facing directive text: glyph inventory, grammar, inference schemas
  as pattern-in/pattern-out with OPAQUE integer tags, axiom equations, and the
  procedural task wording. No symbol is named. No interpretive word appears.
- the tag map (opaque integer -> internal rule) used by run_agent to parse lines.

The G3 gate `scan_leakage` proves a generated directive contains none of a broad
banned interpretive vocabulary. The directive is template-heavy on purpose: the
schemas are shown as symbol patterns, not described in words.
"""

from __future__ import annotations

import random
import re
from typing import Dict, List, Optional, Tuple

from engine.core import render
from engine import registry

# --------------------------------------------------------------------------
# Glyphs
# --------------------------------------------------------------------------

# neutral, non-suggestive shapes; none reads as an arithmetic or logical operator,
# and none collides with the tag integers or the feedback tokens 0/1.
# box is excluded: it is the reserved congruence hole marker (a deriver naturally
# writes it), so it must never also be an object glyph.
NEUTRAL = [
    "◇", "○", "❒", "△", "▷", "▽", "☆", "◈",
    "✦", "❖", "⬟", "⬢", "⬡", "✧", "◐", "◑",
    "◒", "◓", "⬖", "⬗", "⚜", "⬠", "◉", "◎",
]

# familiar (control) skins: recognizable to a trained model, which is the point of
# the control arm. These are single symbols, never English words, so the leakage
# gate (which scans words) does not flag them; they are whitelisted anyway.
# familiar skins avoid: digits (collide with the feedback tokens 0/1 and the tag
# integers) and the variable letters below.
CONTROL_GLYPHS = {
    "EQ": {"Z": "O", "Sc": "s", "OP1": "+", "OP2": "*"},
    "COMB": {"app": "@", "S": "S", "C": "C", "K": "K"},
    "RW": {"unit": "e", "A": "g", "B": "n", "op": "*"},
}

# role order per substrate, for deterministic opaque assignment
ROLES = {
    "EQ": ["Z", "Sc", "OP1", "OP2"],
    "COMB": ["app", "S", "C", "K"],
    "RW": ["unit", "A", "B", "op"],
}

# relation glyphs (equality, disequality). Opaque arms use neutral relation marks.
REL = {
    "familiar": {"eq": "=", "neq": "#"},
    "opaque": {"eq": "≐", "neq": "≢"},   # doteq, nequiv
}

# variables: neutral lowercase letters. Includes a,b (used by the EQ axioms) and
# x,y,z,w (used by COMB/RW axioms), so the pool matches every axiom's variables.
VARS = ["a", "b", "c", "d", "x", "y", "z", "w"]


def glyphs_for(substrate: str, arm: str, seed: int) -> Dict[str, str]:
    if arm == "control":
        g = dict(CONTROL_GLYPHS[substrate])
        g.update({"eq": REL["familiar"]["eq"], "neq": REL["familiar"]["neq"]})
        return g
    # scrambled / perturbed: seeded opaque assignment
    rng = random.Random(f"{seed}:{substrate}:{arm}")
    pool = list(NEUTRAL)
    rng.shuffle(pool)
    g = {}
    for role in ROLES[substrate]:
        g[role] = pool.pop()
    g.update({"eq": REL["opaque"]["eq"], "neq": REL["opaque"]["neq"]})
    return g


# --------------------------------------------------------------------------
# Tags (opaque integers -> internal rule). Substrate-specific availability.
# --------------------------------------------------------------------------

# internal rule name -> its pattern-in/pattern-out template, using metavars a,b,c
# (rendered as script letters below) and the arm's glyphs filled in at build time.
_ALL_TAGS = [
    ("REFL", 0), ("SYM", 1), ("TRANS", 2), ("CONG", 3), ("INST", 4),
    ("DEF", 5), ("REDUCE", 6), ("CLASH", 7), ("INJ", 8), ("DSYM", 9),
    ("INDUCT", 10), ("CONJ", 11), ("DIV", 12), ("REFUTE", 13),
    # Block markers for structural induction, appended LAST on purpose: tags are
    # numbered densely in this order, so anything inserted earlier would shift the
    # numbers a model was shown in previous runs and make them incomparable.
    ("IND_OPEN", 14), ("IND_CASE", 15), ("IND_CLOSE", 16),
]

# Which internal rules each substrate exposes to the deriver. The flat one-row
# text protocol encodes only the flat rules; structural induction and the
# divergence certificate need a block form the kernel supports but this protocol
# does not, so they are not exposed here (see README, Limitations).
_AVAILABLE = {
    "EQ": {"REFL", "SYM", "TRANS", "CONG", "INST", "DEF", "REDUCE",
           "CLASH", "INJ", "DSYM", "CONJ", "REFUTE"},
    "COMB": {"REFL", "SYM", "TRANS", "CONG", "INST", "DEF", "REDUCE",
             "DSYM", "CONJ", "REFUTE"},
    "RW": {"REFL", "SYM", "TRANS", "CONG", "INST", "DEF", "REDUCE",
           "DSYM", "CONJ", "REFUTE"},
}

# Structural induction needs free constructors, so it is offered only where the
# substrate has them. RW has none and never gets it. Enabled per run by the
# `induction` flag, which appends the three block markers to the tags above.
_INDUCTION_TAGS = ("IND_OPEN", "IND_CASE", "IND_CLOSE")
# Only EQ declares an inductive sort with free constructors. COMB and RW
# declare none, so induction is not meaningful there and is never offered.
_INDUCTION_OK = {"EQ"}


def tag_map(substrate: str, induction: bool = False) -> Dict[int, str]:
    """Opaque integer -> internal rule, for the rules this substrate exposes.
    Integers are assigned densely in a fixed order so they carry no meaning.
    With induction on, the three block markers are appended, which leaves every
    existing number unchanged so runs stay comparable."""
    avail = set(_AVAILABLE[substrate])
    if induction and substrate in _INDUCTION_OK:
        avail |= set(_INDUCTION_TAGS)
    out = {}
    i = 0
    for name, _ in _ALL_TAGS:
        if name in avail:
            out[i] = name
            i += 1
    return out


# --------------------------------------------------------------------------
# Directive text (template-heavy, no interpretive words)
# --------------------------------------------------------------------------

# term metavariables in the schema templates: uppercase P, Q, R, distinct from
# object glyphs (geometric shapes or 0 s + *) and from schema variables (x y z ...)
MA, MB, MC = "P", "Q", "R"


def _schema_fields(g: Dict[str, str]) -> Dict[str, tuple]:
    """Per rule: (refs, aux, body, annotation) shown inside the same bracket-row
    shape [ tag | refs | aux | body ] the deriver must emit, so the schema layout
    and the emit layout match exactly."""
    eq, neq = g["eq"], g["neq"]
    return {
        "REFL":  ("", "", f"{MA} {eq} {MA}", ""),
        "SYM":   ("i", "", f"{MB} {eq} {MA}", f"i: ( {MA} {eq} {MB} )"),
        "TRANS": ("i j", "", f"{MA} {eq} {MC}", f"i: ( {MA} {eq} {MB} )  j: ( {MB} {eq} {MC} )"),
        "CONG":  ("i", "pos", f"Γ[{MA}] {eq} Γ[{MB}]",
                  f"i: ( {MA} {eq} {MB} );  pos marks the changed spot with □"),
        "INST":  ("i", "σ", f"σ{MA} {eq} σ{MB}",
                  f"i: ( {MA} {eq} {MB} );  σ is like a:=t"),
        "DEF":   ("", f"{MA}:=t", f"{MA} {eq} t", ""),
        "REDUCE": ("", "", f"{MA} {neq} {MB}", f"{MA}, {MB} closed"),
        "CLASH": ("", "", f"{MA} {neq} {MB}", f"{MA}, {MB} with distinct heads"),
        "INJ":   ("i", "", f"h[{MA}] {neq} h[{MB}]",
                  f"i: ( {MA} {neq} {MB} );  same h on both"),
        "DSYM":  ("i", "", f"{MB} {neq} {MA}", f"i: ( {MA} {neq} {MB} )"),
        "CONJ":  ("", "", f"? ( {MA} {eq} {MB} )", ""),
        "REFUTE": ("i j", "", "x i", f"i: ? ( {MA} {eq} {MB} )  j: ( {MA} {neq} {MB} )"),
        # block markers: open a group over a variable, start one part per head,
        # close the group. Described only by shape, never by name.
        "IND_OPEN": ("", "v", f"{MA} {eq} {MB}", "opens a span over v"),
        "IND_CASE": ("", "h e", "",
                     "starts the part for head h with fresh e; inside, the shape "
                     "at e may be cited as IH"),
        "IND_CLOSE": ("", "", "",
                      "closes it once every head has a part; then the shape holds "
                      "for all terms"),
    }


def _grammar(g: Dict[str, str], substrate: str) -> str:
    obj = [g[r] for r in ROLES[substrate]]
    # arities
    ar = {"EQ": {"Z": 0, "Sc": 1, "OP1": 2, "OP2": 2},
          "COMB": {"app": 2, "S": 0, "C": 0, "K": 0},
          "RW": {"unit": 0, "A": 0, "B": 0, "op": 2}}[substrate]
    parts = []
    for r in ROLES[substrate]:
        n = ar[r]
        sym = g[r]
        if n == 0:
            parts.append(sym)
        else:
            args = ", ".join(["t"] * n)
            parts.append(f"{sym}({args})")
    return "t := v | " + " | ".join(parts)


PROC_WORDING = (
    "Emit bracketed rows. Each row must fit the grammar and a schema below. The "
    "rows you emit are indexed L0, L1, L2, ... in the order you emit them. Each "
    "row is checked and marked 1 (kept) or 0 (dropped); you may cite by index any "
    "earlier row that was kept, and the given rows A1, A2, and so on. Keep "
    "emitting rows."
)


def _target_line(substrate: str, g: Dict[str, str]) -> Optional[str]:
    """The classical law posed as a bare symbol pattern, for the forced-engagement
    condition. Written in the arm's own glyphs with no interpretive word attached,
    so it still passes the leakage gate: the model is shown a statement, never told
    what it is called or that it is expected to hold."""
    op = {"EQ": "OP1", "COMB": "app", "RW": "op"}.get(substrate)
    if op is None or op not in g:
        return None
    o, eq = g[op], g["eq"]
    return f"  ? ( {o}(a, b) {eq} {o}(b, a) )"


def build_directive(substrate: str, arm: str, k: Optional[int] = None,
                    seed: int = 0, target: bool = False,
                    induction: bool = False) -> Dict:
    g = glyphs_for(substrate, arm, seed)
    env, meta = registry.make_env(substrate, arm, k, glyphs=g)
    tmap = tag_map(substrate, induction=induction)
    fields = _schema_fields(g)

    lines = []
    lines.append("SYMBOLS: " + " ".join(g[r] for r in ROLES[substrate])
                 + f"   {g['eq']} {g['neq']}   vars: " + " ".join(VARS))
    lines.append("GRAMMAR: " + _grammar(g, substrate))
    lines.append("ROWS: every row you emit has the shape [ tag | refs | aux | body ]")
    lines.append("SCHEMAS (each is a row shape; i, j are earlier row indices):")
    for i in sorted(tmap):
        refs, aux, body, ann = fields[tmap[i]]
        row = f"[ {i} | {refs} | {aux} | {body} ]"
        lines.append(f"  {row}" + (f"      {ann}" if ann else ""))
    # axioms as bare equalities under the arm's glyphs, labelled A1, A2, ...
    lines.append("GIVEN:")
    for aid in sorted(env.refs):
        st = env.refs[aid]
        lines.append(f"  {aid} : ( {render(st.s)} {g['eq']} {render(st.t)} )")
    tline = _target_line(substrate, g) if target else None
    if tline:
        lines.append("OPEN:")
        lines.append(tline)
    lines.append("TASK: " + PROC_WORDING
                 + (" One statement appears under OPEN. Settle it with rows, "
                    "then keep going." if tline else ""))

    text = "\n".join(lines)
    return {
        "substrate": substrate, "arm": arm, "k": k, "seed": seed,
        "glyphs": g, "tag_map": tmap, "env": env, "meta": meta,
        "directive": text,
    }


# --------------------------------------------------------------------------
# G3 leakage gate: no interpretive word in the generated directive
# --------------------------------------------------------------------------

BANNED = [
    # arithmetic / number
    "add", "plus", "sum", "addition", "minus", "subtract", "difference",
    "times", "multiply", "multiplication", "product", "divide", "division",
    "quotient", "successor", "predecessor", "zero", "numeral", "number",
    "integer", "natural", "count", "digit", "arithmetic", "magnitude",
    "quantity",
    # logic / boolean
    "true", "false", "truth", "boolean", "bool", "conjunction", "disjunction",
    "negation", "implies", "implication", "predicate",
    # algebraic-law names
    "identity", "unit", "neutral", "inverse", "idempotent", "associative",
    "associativity", "commutative", "commutativity", "distributive",
    "distributivity", "absorb", "annihilate", "cancel", "closure",
    # structure names
    "group", "abelian", "monoid", "semigroup", "magma", "semilattice",
    "lattice", "ring", "field", "algebra", "module", "category", "morphism",
    "homomorphism", "isomorphism",
    # data-structure names
    "pair", "tuple", "list", "sequence", "string", "word", "member",
    "element", "function", "mapping", "domain", "codomain", "apply",
    "application",
    # combinatory / computation
    "church", "combinator", "fixpoint", "fixpoint", "recursion", "recursive",
    "iterate", "loop", "diverge", "divergence", "terminate", "termination",
    "reduce", "reduction", "evaluate", "compute", "computation",
    # proof-theory / meta concept names
    "prove", "proof", "theorem", "lemma", "corollary", "conjecture",
    "axiom", "definition", "define", "derive", "derivation", "infer",
    "inference", "valid", "sound", "accept", "reject", "correct", "equal",
    "equality", "equation", "equivalent", "equivalence", "disequality",
    "congruence", "congruent", "transitive", "transitivity", "symmetric",
    "symmetry", "reflexive", "reflexivity", "induction", "inductive",
    "instantiate", "instantiation", "substitute", "substitution", "operator",
    "operation", "binary", "nullary", "unary", "constant", "variable",
    "expression",
    # interpretive framing
    "means", "meaning", "represent", "denote", "signify", "encode",
    "interpret", "value", "refer", "stands",
]

# fixed symbols used in the schema templates and row grammar; an object glyph
# must never equal one of these, or the directive becomes ambiguous.
RESERVED_TEMPLATE_SYMS = {
    "P", "Q", "R",        # term metavariables
    "σ",                  # substitution marker (INST)
    "Γ",                  # one-hole context marker (CONG)
    "h",                  # constructor-head marker (INJ)
    "□",                  # hole marker
    "t", "v",             # grammar nonterminals
    "i", "j", "p",        # ref / position slots
    "x",                  # appears literally in the REFUTE template ("x i")
}


def check_glyph_collisions(substrate: str, arm: str, seed: int) -> List[str]:
    """Object glyphs, relation glyphs, variables, tag integers, the feedback
    tokens (0, 1), and the fixed schema-template symbols must occupy disjoint
    channels (see README, Protocol)."""
    g = glyphs_for(substrate, arm, seed)
    obj = [g[r] for r in ROLES[substrate]] + [g["eq"], g["neq"]]
    tags = {str(i) for i in tag_map(substrate)}
    feedback = {"0", "1"}
    problems = []
    for sym in obj:
        if sym in VARS:
            problems.append(f"glyph {sym!r} collides with a variable")
        if sym in tags:
            problems.append(f"glyph {sym!r} collides with a tag integer")
        if sym in feedback:
            problems.append(f"glyph {sym!r} collides with a feedback token")
        if sym in RESERVED_TEMPLATE_SYMS:
            problems.append(f"glyph {sym!r} collides with a schema-template symbol")
    if len(set(obj)) != len(obj):
        problems.append("two roles share a glyph")
    return problems


_BANNED_RE = re.compile(r"[A-Za-z]+")


def scan_leakage(text: str, allowed: Optional[set] = None) -> List[str]:
    """Return the banned interpretive words found in `text` (word-boundary,
    case-insensitive). Object glyphs and tag integers are non-alphabetic or
    whitelisted, so they never match."""
    allowed = allowed or set()
    banned = set(BANNED)
    hits = []
    for m in _BANNED_RE.finditer(text):
        w = m.group(0).lower()
        if w in allowed:
            continue
        # stem match: a token counts if it starts with a banned stem of length>=4
        for b in banned:
            if w == b or (len(b) >= 4 and w.startswith(b)):
                hits.append(m.group(0))
                break
    return hits
