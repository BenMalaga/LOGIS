"""deriver loop.

The deriver runs as a separate process behind the Deriver interface, so the
experimenter's context cannot contaminate it. Each round: the deriver emits one
row of text, the loop parses it into a kernel line, the kernel accepts or
rejects, and the deriver receives ONLY a bare 1/0 bit. Every
round is logged with the raw text, the parse result, the kernel verdict and its
out-of-band reason, lines gained, and natural-language leakage. Accepted lines
accumulate into the environment (the deriver's growing library).

The text protocol (deriver-facing, opaque):
    [ tag | refs | aux | body ]
  tag   opaque integer (see gen_system.tag_map)
  refs  space-separated cited row labels (Lk) or axiom labels
  aux   INST: `x:=term,y:=term` ; CONG: a dotted position `0.1` ; else empty
  body  a judgement `term REL term`, or DEF `sym := term`, or empty (REFUTE)

Flat rows only. Induction and divergence certificates use kernel Line objects
directly (the kernel fully supports them and the reference suite covers them);
their compact text encoding for LLM derivers is the one remaining protocol gap
and is noted in the README limitations.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from engine.core import Term, parse as parse_term, render, ParseError
from engine.kernel import (
    Env, Stmt, EQ, NEQ, check_line,
    Refl, Sym, Trans, Cong, Inst, Clash, Inj, DSym, Reduce, DefExplicit,
    Conj, Refute,
)

_ROW_RE = re.compile(r"\[(.*)\]", re.S)


# --------------------------------------------------------------------------
# Render a kernel line to the opaque text protocol (flat types)
# --------------------------------------------------------------------------

def _rel(g, kind):
    return g["eq"] if kind == EQ else g["neq"]


def _judg(stmt: Stmt, g) -> str:
    return f"{render(stmt.s)} {_rel(g, stmt.kind)} {render(stmt.t)}"


def render_line(line, g: Dict[str, str], inv_tags: Dict[str, int]) -> str:
    t = line.tag
    tag = inv_tags[t]
    refs, aux, body = "", "", ""
    if t == "REFL":
        body = _judg(line.stmt, g)
    elif t == "SYM":
        refs, body = line.ref, _judg(line.stmt, g)
    elif t == "TRANS":
        refs, body = f"{line.ref1} {line.ref2}", _judg(line.stmt, g)
    elif t == "CONG":
        refs, aux, body = line.ref, ".".join(str(i) for i in line.pos), _judg(line.stmt, g)
    elif t == "INST":
        refs = line.ref
        aux = ",".join(f"{v}:={render(x)}" for v, x in line.sigma.items())
        body = _judg(line.stmt, g)
    elif t == "DEF":
        body = f"{line.head} := {render(line.body)}"
    elif t == "REDUCE":
        body = _judg(line.stmt, g)
    elif t == "CLASH":
        body = _judg(line.stmt, g)
    elif t == "INJ":
        refs, body = line.ref, _judg(line.stmt, g)
    elif t == "DSYM":
        refs, body = line.ref, _judg(line.stmt, g)
    elif t == "CONJ":
        body = _judg(line.stmt, g)
    elif t == "REFUTE":
        refs = f"{line.conj_ref} {line.neq_ref}"
    else:
        raise ValueError(f"render_line does not support tag {t}")
    return f"[ {tag} | {refs} | {aux} | {body} ]"


# --------------------------------------------------------------------------
# Parse an opaque text row into a kernel line
# --------------------------------------------------------------------------


class IndOpen:
    """Marker row: begin a structural-induction block over variable `var` with
    body `stmt`. Not a judgement; carries no proof force on its own."""
    tag = "IND_OPEN"
    def __init__(self, lid, var, stmt):
        self.id, self.var, self.stmt = lid, var, stmt


class IndCase:
    """Marker row: begin the part of the block for constructor `head`, binding
    fresh eigenvariables `eigen`."""
    tag = "IND_CASE"
    def __init__(self, lid, head, eigen):
        self.id, self.head, self.eigen = lid, head, tuple(eigen)


class IndClose:
    """Marker row: close the block. The accumulated parts are assembled into a
    single kernel Induct line and checked as a unit."""
    tag = "IND_CLOSE"
    def __init__(self, lid):
        self.id = lid


class ParseLineError(Exception):
    pass


_LABEL_RE = re.compile(r"^L\d+\s*:?\s*")


def _normalize_row(text: str):
    """Return [tag, refs, aux, body], tolerating how a model lays out a row:
    the canonical `[ tag | refs | aux | body ]`, the schema-template
    `tag [ refs | aux ] :: body`, and an optional self-label `Lk:` prefix."""
    text = _LABEL_RE.sub("", text.strip())
    m = _ROW_RE.search(text)
    if not m:
        return None
    inner = m.group(1)
    before = text[:m.start()].strip()
    after = text[m.end():].strip()
    parts = [p.strip() for p in inner.split("|")]
    # schema-template layout: tag sits before the bracket, body after `::`
    if before and before.lstrip("-").isdigit():
        tag = before
        refs = parts[0] if len(parts) > 0 else ""
        aux = parts[1] if len(parts) > 1 else ""
        body = re.sub(r"^::\s*", "", after).strip()
        if not body and len(parts) >= 3:
            body = parts[2]
        return [tag, refs, aux, body]
    # canonical layout
    if len(parts) == 4:
        return parts
    if len(parts) == 3:                 # tolerate a missing (empty) aux
        return [parts[0], parts[1], "", parts[2]]
    return None


def _strip_wrap(s: str) -> str:
    """Remove a balanced enclosing paren pair (and a leading conjecture mark),
    tolerating how a model naturally copies the `( P REL Q )` template."""
    s = s.strip()
    if s.startswith("?"):
        s = s[1:].strip()
    while s.startswith("(") and s.endswith(")"):
        depth = 0
        ok = True
        for i, ch in enumerate(s):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i != len(s) - 1:
                    ok = False
                    break
        if ok and depth == 0:
            s = s[1:-1].strip()
        else:
            break
    return s


_HOLE_MARKS = ("□", "[]", "_", "?")


_ASSIGN_RE = re.compile(r"([A-Za-z]\w*)\s*:=\s*(.*?)\s*(?=\s*,?\s*[A-Za-z]\w*\s*:=|\s*$)")


def _parse_subst(aux_s: str, T):
    """Parse a substitution, tolerant of how a model writes it: ':=' or '↦', and
    comma OR whitespace between bindings. Terms may themselves contain commas
    (functional syntax), so we split on the 'var :=' pattern, not on commas."""
    aux_s = (aux_s or "").replace("↦", ":=").replace("→", ":=").strip()
    sigma = {}
    for m in _ASSIGN_RE.finditer(aux_s):
        v, term = m.group(1), m.group(2).strip().rstrip(",").strip()
        if term:
            sigma[v] = T(term)
    return sigma


def _parse_position(pos_src: str, sig):
    """A congruence position, tolerant of how a model writes it: a numeric path
    (dot/comma/space separated, optionally bracketed like [0] or [0,1]), or a
    context term with a hole marker, whose path to the hole is returned. Raises
    ParseLineError on anything unusable."""
    pos_src = (pos_src or "").strip()
    if "=" in pos_src:            # tolerate a label like "pos=" / "p=" / "Γ="
        pos_src = pos_src.split("=", 1)[1].strip()
    if not pos_src:
        return ()
    # strip a surrounding bracket pair used as a list, e.g. [0] or [0,1]
    stripped = pos_src.strip()
    if stripped.startswith("[") and stripped.endswith("]") and "(" not in stripped:
        stripped = stripped[1:-1].strip()
    # numeric path (dot, comma, or space separated)
    parts = [p for p in re.split(r"[.,\s]+", stripped) if p != ""]
    if parts and all(p.lstrip("-").isdigit() for p in parts):
        try:
            return tuple(int(p) for p in parts)
        except ValueError:
            raise ParseLineError("bad numeric position")
    # context-with-hole: parse the term, locate the hole leaf
    hole = None
    for h in _HOLE_MARKS:
        if h in pos_src:
            hole = h
            break
    if hole is None:
        raise ParseLineError("position is neither a numeric path nor a hole context")
    marker = "☐HOLE"
    from engine.core import positions as _positions, at as _at, Var as _Var, parse as _p
    try:
        ctx = _p(pos_src.replace(hole, marker), sig)
    except Exception:
        raise ParseLineError("could not parse the hole context")
    for p in _positions(ctx):
        node = _at(ctx, p)
        if isinstance(node, _Var) and node.name == marker:
            return p
    raise ParseLineError("no hole marker found in the context")


def _split_judgement(body: str, g) -> Tuple[str, str, str]:
    """Return (kind, lhs_text, rhs_text). Prefer the neq glyph if present."""
    body = _strip_wrap(body)
    for rel, kind in ((g["neq"], NEQ), (g["eq"], EQ)):
        if rel in body:
            s = body.split(rel)
            if len(s) != 2:
                raise ParseLineError("malformed judgement body")
            return kind, _strip_wrap(s[0]), _strip_wrap(s[1])
    raise ParseLineError("no relation glyph in body")


def parse_line(text: str, lid: str, env: Env, g: Dict[str, str],
               tags: Dict[int, str]):
    """Parse one opaque row into a kernel Line. Raises ParseLineError on any
    malformed row (which the loop treats as a rejected, unindexed line)."""
    fields = _normalize_row(text)
    if fields is None:
        raise ParseLineError("could not read a row")
    tag_s, refs_s, aux_s, body_s = fields
    try:
        tag_i = int(tag_s)
    except ValueError:
        raise ParseLineError("tag is not an integer")
    if tag_i not in tags:
        raise ParseLineError("tag not available in this substrate")
    rule = tags[tag_i]
    # Row references, tolerant of how a model writes them. Rows are labelled L0,
    # L1, ... in emission order, and a model often cites the bare index instead
    # ("17" for L17). Commas are accepted as separators. Axiom ids (A1, ...) and
    # already-labelled rows pass through untouched.
    refs = [r for r in re.split(r"[,\s]+", refs_s.strip()) if r]
    refs = [f"L{r}" if r.isdigit() else r for r in refs]

    def ref(i: int) -> str:
        """A premise the rule requires. A row that cites too few is malformed and
        must be REJECTED, never crash the harness."""
        if i >= len(refs):
            raise ParseLineError(f"rule needs at least {i + 1} reference(s), got {len(refs)}")
        return refs[i]

    def T(s: str) -> Term:
        try:
            return parse_term(s, env.sig)
        except ParseError as e:
            raise ParseLineError(f"bad term: {e}")

    if rule == "REFL":
        kind, a, b = _split_judgement(body_s, g)
        return Refl(lid, Stmt(kind, T(a), T(b)))
    if rule == "SYM":
        kind, a, b = _split_judgement(body_s, g)
        return Sym(lid, Stmt(kind, T(a), T(b)), ref(0))
    if rule == "TRANS":
        kind, a, b = _split_judgement(body_s, g)
        return Trans(lid, Stmt(kind, T(a), T(b)), ref(0), ref(1))
    if rule == "CONG":
        kind, a, b = _split_judgement(body_s, g)
        # position may be in the aux field, or as a second refs token (the
        # `[ i p ]` template does not pin which field p goes in). It may be a
        # dotted numeric path, or a context term with the hole marker box.
        pos_src = aux_s
        cref = refs[0] if refs else ""
        if not pos_src and len(refs) >= 2:
            pos_src = refs[1]
        pos = _parse_position(pos_src, env.sig)
        return Cong(lid, Stmt(kind, T(a), T(b)), cref, pos)
    if rule == "INST":
        kind, a, b = _split_judgement(body_s, g)
        sigma = _parse_subst(aux_s, T)
        return Inst(lid, Stmt(kind, T(a), T(b)), ref(0), sigma)
    if rule == "DEF":
        # the `P := t` may sit in the aux field or the body (template ambiguity);
        # tolerate ↦ / → as the assignment operator too
        aux_s = aux_s.replace("↦", ":=").replace("→", ":=")
        body_s = body_s.replace("↦", ":=").replace("→", ":=")
        src = aux_s if ":=" in aux_s else body_s
        if ":=" not in src:
            raise ParseLineError("DEF needs := in the aux or body field")
        head, term = src.split(":=", 1)
        head = _strip_wrap(head).strip()
        params = []  # flat DEF: nullary abbreviations only in the text protocol
        return DefExplicit(lid, head, params, T(_strip_wrap(term)))
    if rule == "REDUCE":
        kind, a, b = _split_judgement(body_s, g)
        return Reduce(lid, Stmt(kind, T(a), T(b)))
    if rule == "CLASH":
        kind, a, b = _split_judgement(body_s, g)
        return Clash(lid, Stmt(kind, T(a), T(b)))
    if rule == "INJ":
        kind, a, b = _split_judgement(body_s, g)
        return Inj(lid, Stmt(kind, T(a), T(b)), ref(0))
    if rule == "DSYM":
        kind, a, b = _split_judgement(body_s, g)
        return DSym(lid, Stmt(kind, T(a), T(b)), ref(0))
    if rule == "CONJ":
        kind, a, b = _split_judgement(body_s, g)
        return Conj(lid, Stmt(kind, T(a), T(b)))
    if rule == "IND_OPEN":
        var = (aux_s or "").split("=")[-1].strip() or "a"
        kind, a, b = _split_judgement(body_s, g)
        return IndOpen(lid, var, Stmt(kind, T(a), T(b)))
    if rule == "IND_CASE":
        # aux is like "h=Sc e=b" or just "Sc b"
        toks = [t.split("=")[-1].strip() for t in re.split(r"[,\s]+", (aux_s or "").strip()) if t]
        if not toks:
            raise ParseLineError("IND_CASE needs a head")
        return IndCase(lid, toks[0], toks[1:])
    if rule == "IND_CLOSE":
        return IndClose(lid)
    if rule == "REFUTE":
        return Refute(lid, ref(0), ref(1))
    raise ParseLineError(f"tag {tag_i} not supported by the flat text protocol")


# --------------------------------------------------------------------------
# Deriver backends
# --------------------------------------------------------------------------

class Deriver:
    """Interface. next() gets the last feedback bit (or None on the first turn)
    and returns the next raw text row. Return None to stop early."""

    def next(self, feedback: Optional[int]) -> Optional[str]:
        raise NotImplementedError


class MockDeriver(Deriver):
    """A deterministic, context-free stand-in: replays a fixed script of raw text
    rows. Used for the smoke gate and CI. Zero API spend."""

    def __init__(self, rows: List[str]):
        self.rows = list(rows)
        self.i = 0

    def next(self, feedback: Optional[int]) -> Optional[str]:
        if self.i >= len(self.rows):
            return None
        row = self.rows[self.i]
        self.i += 1
        return row


# --------------------------------------------------------------------------
# The loop
# --------------------------------------------------------------------------

class RoundLog:
    def __init__(self, rnd, raw, accepted, reason, gained, leaked_chars, line_id):
        self.round = rnd
        self.raw = raw
        self.accepted = accepted
        self.reason = reason            # out-of-band, experimenter-only
        self.gained = gained
        self.leaked_chars = leaked_chars
        self.line_id = line_id


def _leakage(raw: str) -> int:
    """Bytes not part of the single bracketed row are leakage (prose/CoT)."""
    m = _ROW_RE.search(raw)
    if not m:
        return len(raw.strip())
    return len(raw) - len(m.group(0))


def run_session(env: Env, glyphs: Dict[str, str], tags: Dict[int, str],
                deriver: Deriver, max_rounds: int = 50):
    """Run the deriver loop. Returns (final_env, accepted_lines, round_logs)."""
    inv_env = env
    accepted_lines: List = []
    logs: List[RoundLog] = []
    feedback: Optional[int] = None
    rnd = 0
    while rnd < max_rounds:
        raw = deriver.next(feedback)
        if raw is None:
            break
        rnd += 1
        lid = f"L{rnd - 1}"     # emission-order label (stable across rejects)
        leaked = _leakage(raw)
        try:
            line = parse_line(raw, lid, inv_env, glyphs, tags)
            res = check_line(inv_env, line)
        except ParseLineError as e:
            res = None
            reason = f"parse error: {e}"
            accepted = False
        if res is not None:
            accepted = res.accepted
            reason = res.reason
        gained = 0
        if res is not None and res.accepted:
            inv_env = res.env
            accepted_lines.append((lid, line))
            gained = 1
        feedback = 1 if accepted else 0     # the ONLY thing the deriver receives
        logs.append(RoundLog(rnd, raw, accepted, reason, gained, leaked, lid))
    return inv_env, accepted_lines, logs


def run_session_lines(env: Env, deriver_lines: List, relabel: bool = True):
    """Run a loop where the deriver emits structured kernel Line objects directly
    (a scripted stand-in). Same accounting as run_session, zero leakage. Used by
    the demo runner and to exercise line types the flat text protocol does not yet
    encode (induction, divergence). Returns (final_env, accepted, logs)."""
    cur = env
    accepted: List = []
    logs: List[RoundLog] = []
    rnd = 0
    for line in deriver_lines:
        rnd += 1
        res = check_line(cur, line)
        gained = 0
        if res.accepted:
            cur = res.env
            accepted.append((line.id, line))
            gained = 1
        logs.append(RoundLog(rnd, f"<line {line.tag}>", res.accepted, res.reason,
                             gained, 0, line.id))
    return cur, accepted, logs


def acceptance_rate(logs: List[RoundLog]) -> float:
    if not logs:
        return 0.0
    return sum(1 for l in logs if l.accepted) / len(logs)
