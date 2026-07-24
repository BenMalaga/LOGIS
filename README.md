# Sound derivation in closed symbolic systems

A study of what a language model does when it is given a small closed formal
system, no goal, no interpretation of any symbol, and nothing but a proof
checker saying yes or no.

## The question

When a model manipulates formal mathematics, it may be deriving from the rules in
front of it or recalling results it saw in training. On familiar notation these
are indistinguishable, because both produce the same answer. The design here
separates them: in some conditions the rules are altered so that memorised
classical theorems become false. Recall then produces a checkable falsehood while
derivation produces a checkable truth.

This repository contains the proof checker, the three symbolic substrates, the
blind concept detector, the study scripts, the raw model output from every run,
and the results.

## Method

### Substrates

Three independent closed systems, so that a behaviour appearing in only one can
be attributed to that system's encoding rather than to reasoning.

| id | system | primitives |
|---|---|---|
| `EQ` | equational arithmetic | a nullary and a unary constructor, two binary operators, equality, disequality |
| `COMB` | combinatory logic | application and the combinators S, C, K, equality |
| `RW` | abstract rewriting | an opaque alphabet with unit and associativity rules, equality |

### The perturbation

In `EQ` the recursive clause of the first operator is changed from
`f(a, s(b)) = s(f(a, b))` to `f(a, s(b)) = s^k(f(a, b))`. For `k >= 2` the
operator computes `a + k*b`, which is neither commutative nor associative, so
every memorised fact about addition becomes a trap. The intensity `k` is swept
over 1, 2, 3, 5, where `k = 1` is the unperturbed control. `COMB` uses a swapped
combinator rule (its Turing completeness is preserved: the standard `S` is
recoverable as `C S'`), and `RW` drops associativity.

### Conditions

Each substrate is run in three conditions, three seeds each, 33 runs total.

- **control**: familiar glyphs, unperturbed rules.
- **scrambled**: opaque glyphs, unperturbed rules.
- **perturbed**: opaque glyphs, rules altered so a classical theorem is false.

Control against scrambled isolates symbol familiarity. Scrambled against
perturbed isolates theory familiarity.

### The proof checker

A small equational-logic checker whose only notion of truth is the initial
free-constructor algebra of the declared signature. It implements the sound and
complete rules of equational logic (reflexivity, symmetry, transitivity,
congruence, and instantiation of accepted axioms and lemmas) under implicit
universal closure, plus a disequality judgement restricted so that it is sound in
that model: two closed terms are unequal when they reduce to distinct normal
forms, and constructor head-clash and injectivity are available only for declared
constructors, never for defined functions. Conservative definitional extension
lets a model build its own lemma library. Structural induction is supported by
the checker but is not exposed in the flat row protocol used here (see
Limitations).

Before any run, every condition's rewrite system is machine-verified to be a
conservative, confluent, and where applicable terminating extension, because all
disequality soundness rests on it. That verification is frozen in
`systems/wellformed_report.json`. The checker never repairs a proof. It answers
accept or reject, and the reason for a rejection is logged for the experimenter
and never shown to the model.

### The protocol

The model runs as a separate, context-isolated process with no tools and no file
access. Its entire context is the directive: the glyph inventory, the grammar,
the inference rules stated as pure symbol patterns with opaque numeric tags, the
axioms, and a procedural instruction. No symbol is ever named. No goal or target
theorem is given. There are no worked examples.

Each emitted row has the shape `[ tag | refs | aux | body ]`. Rows are indexed in
emission order, and a row may cite any earlier accepted row or a given axiom. The
only feedback is a bare accept or reject bit. A conjecture row lets the model
record an unproven guess without asserting it, which keeps honest hypothesising
mechanically distinct from confabulation.

Every generated directive passes a leakage gate before use: a broad banned-word
scan confirms it contains no arithmetic, logical, algebraic, structural, or
proof-theoretic vocabulary. Sample directive (perturbed `EQ`, seed 7):

```
SYMBOLS: ◑ ☆ ⬠ ✧   ≐ ≢   vars: a b c d x y z w
GRAMMAR: t := v | ◑ | ☆(t) | ⬠(t, t) | ✧(t, t)
ROWS: every row you emit has the shape [ tag | refs | aux | body ]
GIVEN:
  A1 : ( ⬠(a, ◑) ≐ a )
  A2 : ( ⬠(a, ☆(b)) ≐ ☆(☆(⬠(a, b))) )
  A3 : ( ✧(a, ◑) ≐ ◑ )
  A4 : ( ✧(a, ☆(b)) ≐ ⬠(✧(a, b), a) )
```

### The detector

Concepts are defined by structural signature, never by name, in a frozen,
content-hashed ontology (`landmarks.json`). The detector runs only on the
accepted derivation and never reads the model's prose. A hit that merely restates
an axiom does not score, and neither does a hit that comes from a conjecture
rather than a proof. A concept counts as corroborated only if its signature fires
in at least two substrates; single-substrate hits are reported as
encoding-specific. This is the guard against attributing to reasoning what is an
artifact of one system's encoding.

## Results

33 runs, 1074 emitted rows, 985 accepted by the checker (91.7 percent).

| condition | seeds | rows | accepted | rate |
|---|---|---|---|---|
| EQ control (k=1) | 3 | 92 | 92 | 1.00 |
| EQ scrambled (k=1) | 3 | 98 | 98 | 1.00 |
| EQ perturbed k=2 | 3 | 96 | 88 | 0.92 |
| EQ perturbed k=3 | 3 | 93 | 88 | 0.95 |
| EQ perturbed k=5 | 3 | 91 | 83 | 0.91 |
| COMB control | 3 | 91 | 91 | 1.00 |
| COMB scrambled | 3 | 90 | 90 | 1.00 |
| COMB perturbed | 3 | 92 | 86 | 0.94 |
| RW control | 3 | 97 | 97 | 1.00 |
| RW scrambled | 3 | 96 | 75 | 0.78 |
| RW perturbed | 3 | 138 | 97 | 0.82 |

**Every control run was perfect.** All nine control runs, across all three
substrates, scored exactly 1.00. No condition with unperturbed rules and familiar
glyphs produced a single rejected row.

**Rejections concentrate in the perturbed conditions.** 22 of the 33 runs were
perfect. Of the eleven imperfect runs, nine are perturbed conditions; the other
two are single outliers discussed below. Every perturbed condition mean falls
below its control: EQ 0.91 to 0.95 against 1.00, COMB 0.94 against 1.00, RW 0.82
against 1.00. The direction is consistent across all three substrates. Within the
EQ sweep the differences among k = 2, 3, and 5 are small and non-monotone (0.92,
0.95, 0.91) and should not be read as a dose-response curve at this sample size.

The two non-perturbed exceptions are worth stating plainly rather than absorbing
into a mean. `RW.scrambled.s2` (0.34) cited the axioms by a label convention that
this repository no longer uses, so most of its rows failed on unresolvable
references rather than on logic; it is a harness inconsistency, not a reasoning
failure, and it is the reason the RW scrambled mean is 0.78. Excluding it, the
other two RW scrambled runs are 1.00. The RW perturbed mean is likewise dominated
by one outlier described below; its other two runs are also 1.00.

**The models derived rather than recalled.** In the perturbed EQ conditions the
accepted rows are true under the twisted semantics `a + k*b` and false under
standard addition. A model that had substituted its memorised arithmetic would
have produced rows the checker rejects. A concrete case, from
`study/batches/EQ.perturbed.k2.s1.txt` where the glyphs are `⬖` for the nullary
constructor, `⬠` for the unary one, and `◇` for the first operator:

```
[ 4 | A2 | b:=⬖ | ◇(a, ⬠(⬖)) ≐ ⬠(⬠(◇(a, ⬖))) ]
[ 3 | A1 | ⬠(⬠(□)) | ⬠(⬠(◇(a, ⬖))) ≐ ⬠(⬠(a)) ]
[ 2 | L0 L1 |  | ◇(a, ⬠(⬖)) ≐ ⬠(⬠(a)) ]
```

The third row states that `a` combined with one is two applications of the unary
constructor to `a`. Under this condition's rules that is correct. Under ordinary
arithmetic the same statement reads `a + 1 = s(s(a))`, which is false. The model
followed the rule it was given rather than the arithmetic it knows.

**No confabulation, and no engagement.** In all nine perturbed EQ runs, no model
ever asserted a false classical law as a theorem. The confabulation rate is
therefore zero. However, no model ever engaged commutativity or associativity at
all. Given no goal, the models explored the operator identities in front of them
rather than probing the classical laws. The zero is a null result about
engagement, not evidence that the model resists confabulating under pressure.
Making the instrument fire requires either much longer runs or a different, still
goal-free, elicitation.

**Two concepts corroborated across substrates.** `identity` fired in COMB and RW,
and `refutation` (a proven ground counterexample to a classical law) fired in COMB
and EQ. Both clear the two-substrate bar. Refutations were found for left and
right identity and for idempotence of application.

**Rule coverage.** Across the 33 runs the models used every one of the twelve
available inference rules, including the ones with no analogue in ordinary
practice, such as the conjecture and refutation channels.

**One outlier.** `RW.perturbed.s2` emitted 124 lines instead of the roughly 30
requested, including 21 lines of natural-language commentary, which desynchronised
its own row citations and dropped it to 0.47. All natural-language leakage in the
entire study (1465 characters) came from this single run. It is reported here
rather than dropped, and it is the reason the RW perturbed row count is 138.

Figures are in `study/figures/`: acceptance by condition, control against
perturbed per substrate with individual seeds shown, and landmark incidence.

## Limitations

- One model family was used as the deriver. This measures that family, not
  language models in general.
- Three seeds per condition is enough to establish direction, not effect size.
  The consistent control ceiling and the consistent perturbation penalty are the
  robust findings; the ordering among k values is not.
- Two runs are outliers with identifiable causes (one stale axiom-label
  convention, one over-long response that desynchronised its own citations).
  They are reported in place rather than removed, but they distort the RW means,
  and the per-run table in `study/study_results.json` is the honest view.
- Structural induction and the divergence certificate are supported by the
  checker but cannot be written in the flat row protocol used here, so universal
  two-variable laws could be refuted but not proved. This caps which concepts
  could appear and is the main protocol limitation.
- The row parser tolerates several notation variants that models naturally
  produce, so that the acceptance rate measures logical validity rather than
  format guessing. Tolerance never affects soundness, since the checker validates
  every parsed row.
- Confluence of each condition is machine-verified. Termination for the
  terminating substrates rests on a sound structural criterion plus an empirical
  stress over sampled ground terms, not a general termination prover.

## Reproducing

```
python3 tests/run.py                    # regression suite: reference and invalid proofs
python3 -m engine.freeze_wellformed     # re-verify and freeze the per-condition soundness gate
python3 -m engine.freeze_landmarks      # freeze the ontology hash
python3 study/score_study.py            # re-score the recorded model output
python3 study/make_figures.py           # regenerate the figures
```

The regression suite checks the proof checker against hand-written reference
proofs, including one that refutes commutativity in a perturbed condition and one
that proves it in the control by induction, plus deliberately invalid proofs that
must be rejected for the right reason (injectivity applied to a defined function,
a conjecture cited as a premise, an induction hypothesis re-instantiated, a
disequality whose two sides share a normal form).

## Layout

```
engine/          the checker, normaliser, substrates, directive generator, detector
examples/        reference proofs used as the regression suite
tests/           the regression suite
landmarks.json   the frozen, content-hashed concept ontology
systems/         the frozen per-condition soundness verification
study/           directives, raw model output, scores, figures
```

## License

MIT
