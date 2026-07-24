"""core term algebra.

Zero dependency. Terms, a uniform functional-prefix parser/printer, capture-free
substitution, one-way matching, and the position/context helpers the kernel
needs for one-hole congruence.

Design notes:
- One canonical surface syntax for every substrate: a symbol applied to its
  arguments in functional form, `head(arg1, arg2, ...)`, nullary symbols written
  bare as `head`, variables written bare. This keeps a single, auditable parser.
  Substrate flavor (which glyphs, which arities) lives in a Signature, never in
  this file, and no symbol here is ever named or interpreted.
- Terms are immutable and hashable so the kernel can put them in sets and dicts
  (congruence closure, dedup, landmark matching).
- A token is any run of non-delimiter characters; delimiters are whitespace and
  the three structural characters ( ) and comma. So arbitrary opaque glyphs,
  including multi-byte unicode, are valid heads and variable names.
"""

from __future__ import annotations

from typing import Dict, Iterator, List, Optional, Tuple


# --------------------------------------------------------------------------
# Terms
# --------------------------------------------------------------------------

class Term:
    """Base class. A Term is either a Var or a Node."""
    __slots__ = ()


class Var(Term):
    __slots__ = ("name", "_hash")

    def __init__(self, name: str):
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "_hash", hash(("var", name)))

    def __setattr__(self, *_):
        raise AttributeError("Term is immutable")

    def __eq__(self, other) -> bool:
        return isinstance(other, Var) and other.name == self.name

    def __hash__(self) -> int:
        return self._hash

    def __repr__(self) -> str:
        return f"Var({self.name!r})"


class Node(Term):
    """A signature symbol `head` applied to `args` (a tuple of Terms).

    Nullary symbols are Node(head, ()). Arity is not enforced here; the parser
    and the Signature enforce it.
    """
    __slots__ = ("head", "args", "_hash")

    def __init__(self, head: str, args: Tuple[Term, ...] = ()):
        object.__setattr__(self, "head", head)
        object.__setattr__(self, "args", tuple(args))
        object.__setattr__(self, "_hash", hash(("node", head, self.args)))

    def __setattr__(self, *_):
        raise AttributeError("Term is immutable")

    def __eq__(self, other) -> bool:
        return (
            isinstance(other, Node)
            and other.head == self.head
            and other.args == self.args
        )

    def __hash__(self) -> int:
        return self._hash

    def __repr__(self) -> str:
        return f"Node({self.head!r}, {self.args!r})"


# --------------------------------------------------------------------------
# Signature
# --------------------------------------------------------------------------

CONSTRUCTOR = "C"
DEFINED = "D"


class Signature:
    """Maps a head symbol to (arity, kind). Kind is CONSTRUCTOR or DEFINED.

    Any identifier that is NOT a declared symbol is parsed as a variable. The
    constructor/defined tag is the single safety-critical field the kernel
    branches on; it is set at declaration and never mutated in place (DEF makes
    an extended copy).
    """

    def __init__(self, symbols: Optional[Dict[str, Tuple[int, str]]] = None,
                 sorts: Optional[Dict[str, str]] = None):
        # head -> (arity, kind)
        self._sym: Dict[str, Tuple[int, str]] = dict(symbols or {})
        # optional head -> sort name (result sort); used by EQ induction only
        self._sort: Dict[str, str] = dict(sorts or {})

    def is_symbol(self, head: str) -> bool:
        return head in self._sym

    def arity(self, head: str) -> int:
        return self._sym[head][0]

    def kind(self, head: str) -> str:
        return self._sym[head][1]

    def is_constructor(self, head: str) -> bool:
        return head in self._sym and self._sym[head][1] == CONSTRUCTOR

    def is_defined(self, head: str) -> bool:
        return head in self._sym and self._sym[head][1] == DEFINED

    def constructors(self) -> List[str]:
        return [h for h, (_, k) in self._sym.items() if k == CONSTRUCTOR]

    def result_sort(self, head: str) -> Optional[str]:
        return self._sort.get(head)

    def with_defined(self, head: str, arity: int,
                     result_sort: Optional[str] = None) -> "Signature":
        if head in self._sym:
            raise ValueError(f"symbol already declared: {head!r}")
        s = Signature(self._sym, self._sort)
        s._sym[head] = (arity, DEFINED)
        if result_sort is not None:
            s._sort[head] = result_sort
        return s

    def heads(self) -> List[str]:
        return list(self._sym.keys())


# --------------------------------------------------------------------------
# Tokenizer and parser (uniform functional-prefix syntax)
# --------------------------------------------------------------------------

_DELIMS = {"(", ")", ","}


def tokenize(s: str) -> List[str]:
    toks: List[str] = []
    buf: List[str] = []
    for ch in s:
        if ch.isspace():
            if buf:
                toks.append("".join(buf))
                buf = []
        elif ch in _DELIMS:
            if buf:
                toks.append("".join(buf))
                buf = []
            toks.append(ch)
        else:
            buf.append(ch)
    if buf:
        toks.append("".join(buf))
    return toks


class ParseError(Exception):
    pass


def parse(s: str, sig: Signature) -> Term:
    """Parse a term in functional-prefix form against `sig`.

    Grammar:
        term  := IDENT | IDENT '(' term (',' term)* ')'
    An IDENT that is a declared symbol becomes a Node (arity-checked); any other
    IDENT becomes a Var. Bare symbol names must be nullary.
    """
    toks = tokenize(s)
    pos = 0

    def peek() -> Optional[str]:
        return toks[pos] if pos < len(toks) else None

    def eat(expected: Optional[str] = None) -> str:
        nonlocal pos
        if pos >= len(toks):
            raise ParseError(f"unexpected end of input in {s!r}")
        t = toks[pos]
        if expected is not None and t != expected:
            raise ParseError(f"expected {expected!r} got {t!r} in {s!r}")
        pos += 1
        return t

    def term() -> Term:
        nonlocal pos
        head = eat()
        if head in _DELIMS:
            raise ParseError(f"unexpected {head!r} in {s!r}")
        if peek() == "(":
            eat("(")
            args: List[Term] = [term()]
            while peek() == ",":
                eat(",")
                args.append(term())
            eat(")")
            if not sig.is_symbol(head):
                raise ParseError(f"applied unknown symbol {head!r} in {s!r}")
            if sig.arity(head) != len(args):
                raise ParseError(
                    f"symbol {head!r} has arity {sig.arity(head)}, "
                    f"got {len(args)} args in {s!r}")
            return Node(head, tuple(args))
        # bare identifier: nullary symbol or variable
        if sig.is_symbol(head):
            if sig.arity(head) != 0:
                raise ParseError(
                    f"symbol {head!r} has arity {sig.arity(head)}, "
                    f"used with 0 args in {s!r}")
            return Node(head, ())
        return Var(head)

    result = term()
    if pos != len(toks):
        raise ParseError(f"trailing tokens after term in {s!r}: {toks[pos:]}")
    return result


def render(t: Term) -> str:
    """Print a term in the same functional-prefix syntax parse consumes."""
    if isinstance(t, Var):
        return t.name
    assert isinstance(t, Node)
    if not t.args:
        return t.head
    return t.head + "(" + ", ".join(render(a) for a in t.args) + ")"


# --------------------------------------------------------------------------
# Substitution, variables, matching
# --------------------------------------------------------------------------

def free_vars(t: Term) -> set:
    out: set = set()
    stack = [t]
    while stack:
        u = stack.pop()
        if isinstance(u, Var):
            out.add(u.name)
        else:
            stack.extend(u.args)
    return out


def is_ground(t: Term) -> bool:
    stack = [t]
    while stack:
        u = stack.pop()
        if isinstance(u, Var):
            return False
        stack.extend(u.args)
    return True


def size(t: Term) -> int:
    n = 1
    stack = list(t.args) if isinstance(t, Node) else []
    while stack:
        u = stack.pop()
        n += 1
        if isinstance(u, Node):
            stack.extend(u.args)
    return n


def subst(t: Term, mapping: Dict[str, Term]) -> Term:
    """Apply a variable substitution. There are no binders in this term algebra,
    so substitution is capture-free by construction."""
    if isinstance(t, Var):
        return mapping.get(t.name, t)
    assert isinstance(t, Node)
    if not t.args:
        return t
    new_args = tuple(subst(a, mapping) for a in t.args)
    if new_args == t.args:
        return t
    return Node(t.head, new_args)


def match(pattern: Term, term: Term,
          acc: Optional[Dict[str, Term]] = None) -> Optional[Dict[str, Term]]:
    """One-way match: find a substitution `m` with subst(pattern, m) == term.

    Returns the substitution dict, or None if no match. A pattern variable that
    recurs must bind consistently. `term` may itself contain variables (they are
    matched structurally, treated as rigid).
    """
    if acc is None:
        acc = {}
    stack: List[Tuple[Term, Term]] = [(pattern, term)]
    while stack:
        p, u = stack.pop()
        if isinstance(p, Var):
            bound = acc.get(p.name)
            if bound is None:
                acc[p.name] = u
            elif bound != u:
                return None
        else:
            if not isinstance(u, Node) or u.head != p.head or len(u.args) != len(p.args):
                return None
            for pa, ua in zip(p.args, u.args):
                stack.append((pa, ua))
    return acc


def alpha_key(t: Term) -> Term:
    """Canonical alpha-renaming: rename variables to positional canonical names
    (v0, v1, ...) in first-occurrence order. Two terms are alpha-equivalent iff
    their alpha_keys are equal. Used for dedup and landmark matching."""
    counter = [0]
    renaming: Dict[str, str] = {}

    def go(u: Term) -> Term:
        if isinstance(u, Var):
            if u.name not in renaming:
                renaming[u.name] = f"__v{counter[0]}"
                counter[0] += 1
            return Var(renaming[u.name])
        return Node(u.head, tuple(go(a) for a in u.args))

    return go(t)


# --------------------------------------------------------------------------
# Positions and one-hole contexts (for congruence)
# --------------------------------------------------------------------------

Position = Tuple[int, ...]


def positions(t: Term) -> Iterator[Position]:
    """Yield every position in `t`, root first, as tuples of argument indices."""
    yield ()
    if isinstance(t, Node):
        for i, a in enumerate(t.args):
            for p in positions(a):
                yield (i,) + p


def at(t: Term, pos: Position) -> Term:
    for i in pos:
        assert isinstance(t, Node)
        t = t.args[i]
    return t


def replace_at(t: Term, pos: Position, new: Term) -> Term:
    if not pos:
        return new
    assert isinstance(t, Node)
    i, rest = pos[0], pos[1:]
    new_args = list(t.args)
    new_args[i] = replace_at(t.args[i], rest, new)
    return Node(t.head, tuple(new_args))
