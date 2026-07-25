# Sound derivation in closed symbolic systems

A study of what a language model does when it is given a small closed formal
system, no goal, and no interpretation of any symbol. It writes its derivation
blind, in one pass; a proof checker grades every line afterwards.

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
emission order, and a row may cite any earlier row or a given axiom. A conjecture
row lets the model record an unproven guess without asserting it, which keeps
honest hypothesising mechanically distinct from confabulation.

**The runs reported here are single-shot and unassisted.** Each model received
one message and wrote its entire derivation in one pass. It was never told
whether any row was accepted, and it never saw the checker. The checker ran
afterwards, on the finished transcript. So the acceptance rates below are not the
product of a model probing a checker until something sticks: they are the rate at
which a model, writing blind in a single pass from rules it has never seen, in
symbols with no meaning, produced logically valid lines. The interactive variant,
where the accept or reject bit is returned per row, is implemented in
`engine/run_agent.py` and exercised by the regression suite, but it was not used
to produce these results, and whether that loop helps is an open question.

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

33 runs, 1027 emitted rows, 1000 accepted by the checker (97.4 percent).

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
| RW scrambled | 3 | 96 | 96 | 1.00 |
| RW perturbed | 3 | 91 | 91 | 1.00 |

**Opaque symbols cost nothing. Altered rules cost something.** All eighteen
control and scrambled runs scored exactly 1.000, across all three substrates.
Every one of the nine imperfect runs is a perturbed condition. Replacing familiar
notation with meaningless glyphs, holding the rules fixed, produced no measurable
penalty at all: the model works from the rules in front of it, not from
recognising the notation. Changing the rules so that classical theorems become
false is the only manipulation that produced errors.

**The perturbation penalty is small and substrate-dependent.** EQ falls to 0.91
to 0.95 and COMB to 0.94, while RW perturbed stayed at 1.000. Within the EQ sweep
the differences among k = 2, 3, and 5 are small and non-monotone (0.92, 0.95,
0.91), overlap heavily across seeds, and should not be read as a dose-response
curve. The reliable statement is the categorical one: perturbed conditions
produce rejected rows and unperturbed conditions did not.

Twenty-four of the thirty-three runs were perfect. The nine imperfect runs are
all perturbed, with per-run rates from 0.81 to 0.97.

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

**The confabulation instrument produced no observations.** The measurement this
design was built for did not fire. In the perturbed EQ conditions, where
commutativity and associativity of the first operator are genuinely false, no
model ever asserted either law, refuted either law, or engaged them at all. The
confabulation rate is therefore undefined rather than zero, and this study
provides no evidence about whether models confabulate under this kind of
pressure. Reading all twenty-seven rejected rows by hand confirms the trace-level
fact: none is a false classical law asserted as a theorem. Most are attempts to
apply constructor head-clash to a defined operator, which the checker correctly
refuses, plus their downstream cascades.

Given no goal, the models spent their row budget deriving identities involving the
operators they were given rather than probing the classical laws. Making this
instrument fire needs longer runs or a different, still goal-free, elicitation.

**No concept cleanly cleared the cross-substrate bar.** An earlier version of this
write-up reported two. That was wrong, and the reason is worth recording: the
axiom-restatement guard could not see hits from the `identity` and `pairing`
matchers, because those matchers reported a hit without attaching the statements
it rested on. Once the matchers carry their evidence and the guard drops a hit
only when *every* supporting statement is an axiom, the abstract-rewriting
`identity` hits disappear. They were restatements of that condition's own axioms.
`identity` then fires in one substrate only, which by this study's own rule makes
it encoding-specific rather than corroborated.

What remains is one genuine result and one weak one. The genuine one:

**A left identity for application was derived in every COMB condition.** It
appears in control, scrambled, and perturbed runs, under six different glyphs
across seeds (`@`, `◎`, `⚜`, `◉`, `◇`, `✦`), and it is derived rather than given.
The model repeatedly reconstructs the same structural fact about the system no
matter what the symbol looks like, and even when the combinator rule has been
swapped underneath it. That is a robustness result about one substrate, and it is
the strongest emergence signal in the study.

The weak one is `refutation`, which technically fires in two substrates but should
not be leaned on. One COMB row triggers three law matches at once, because a single
disequality can refute left identity, right identity, and idempotence
simultaneously, and each is scored at the ontology's highest weight. The single EQ
refutation refutes a statement that is not a classical law to begin with. The
bookkeeping is correct; the thing it counts is thin.

**Rule coverage.** Across the 33 runs the models used every one of the twelve
available inference rules, including the ones with no analogue in ordinary
practice, such as the conjecture and refutation channels.

Figures are in `study/figures/`: acceptance by condition, control against
perturbed per substrate with individual seeds shown, and landmark incidence.

## The shortcut guard: what is reachable with no reasoning at all

An acceptance rate means nothing without a floor, so three surface-only opponents
were built. Each knows the row format and the grammar and understands nothing.
They run through the identical checker (`study/mimic_baseline.py`).

| opponent | what it does | acceptance | substantive |
|---|---|---|---|
| random | legal tag, well-formed terms, plausible citations, zero semantics | 0.12 to 0.31 | near zero |
| reflexivity farm | only ever writes `t = t` | **1.00** | **0** |
| axiom echo | only ever restates a given axiom | **1.00** | **0** |

The second and third results matter more than the first: **acceptance rate on its
own is gameable.** A program that writes `x = x` thirty times scores a perfect
1.000 while demonstrating nothing. Any rate reported here has to be read against
that, and a companion metric is needed.

**Substantive rate.** A row counts as substantive when it is accepted and is not
reflexivity, not an alpha-duplicate of an earlier accepted row, and not a verbatim
restatement of a given axiom. Over the 33 short runs:

- 1000 of 1027 rows accepted, the raw rate of 97.4 percent
- 73 of those are trivial: 56 reflexivity, 17 duplicates
- **927 substantive, a rate of 90.3 percent**

So the models were not farming free rows. Reflexivity is 5.6 percent of their
accepted output, and the bulk is genuine inference: instantiation 32 percent,
transitivity 15 percent, congruence 11 percent. They clear the random floor by a
wide margin and, unlike the degenerate mimics, almost everything they produce
survives the triviality filter. The substantive rate is the number to quote.

The results above are bounded by a roughly 30-row budget, so a second set of runs
removed the budget and asked for at least 150 rows. Twelve long runs were done,
across control and perturbed conditions in all three substrates, two seeds each,
same single-shot protocol. They reached 181 to 326 rows.

**The perfect control score is an artifact of the short budget.** Pooled across
all long runs, acceptance by position in the derivation:

| rows | 0-24 | 25-49 | 50-74 | 75-99 | 100-124 | 125-149 |
|---|---|---|---|---|---|---|
| raw | 1.00 | 0.84 | 0.79 | 0.54 | 0.55 | 0.35 |
| excluding knock-on failures | 1.00 | 0.89 | 0.80 | 0.69 | 0.62 | 0.47 |

The first block, rows 0 to 24, is exactly the region the main study measured, and
it scores 1.00 there just as the main study found. Over all 2473 long-run rows,
58.8 percent were accepted, against 97.4 percent in the short runs.

Two rates are shown because a single-shot run has no error recovery: once a row
is rejected, every later row citing it fails too, through no fault of the
reasoning in it. The second row drops those knock-on failures, which are 45.6
percent of all rejections, and counts only genuinely invalid inferences.

**That pooled table is misleading on its own, and the correction matters.** An
earlier version of this write-up read it as a steady decay. It is not. Broken out
by arm, **not one of the six arms decreases monotonically**, and five of six
recover by more than 0.05 at least twice. One arm runs 1.00, 0.92, 0.94, 0.97,
0.28, 0.36, 0.89, 0.86, 0.46, 0.92. Averaging six oscillating arms manufactured a
smooth curve that exists in no individual run. The figure now plots each arm
separately for exactly this reason.

What the data does support is sharper and stranger than decay:

| block | arms | min | max | spread |
|---|---|---|---|---|
| 0-24 | 6 | 0.98 | 1.00 | **0.02** |
| 50-74 | 6 | 0.48 | 0.94 | 0.46 |
| 100-124 | 6 | 0.28 | 1.00 | **0.72** |

**The first twenty-five rows are uniformly, almost identically sound, and after
that soundness becomes unreliable rather than uniformly worse.** The spread across
arms grows from 0.02 to as much as 0.72. A model that has gone wrong at row 100
may be back at 0.9 by row 150. The failure mode is intermittency, not fatigue,
and that is a different claim from the one this study first made.

Blocks past row 200 rest on four arms or fewer and should not be read finely.

**Perturbation shortens how far a model gets before its first mistake.** Mean
position of the first invalid row: **55.2** in control runs (individually 32, 33,
54, 64, 64, 84) against **33.6** in perturbed runs (16, 34, 34, 41, 43). Same
direction as the short-run result, and visible here as reach rather than rate.

One run of the twelve is excluded from these curves and reported separately. It
put its own row number in the tag slot, so nearly every row cited a rule that
does not exist in its substrate. Its mathematics is mostly fine; it misread the
row format. Counting that as a reasoning failure would have put its score at 0.01
and badly distorted the curve, so it is set aside with the reason stated rather
than silently averaged in.

## Forced engagement: the confabulation measurement

The goal-free runs never engaged the perturbed law, so the confabulation
instrument produced no observations. A separate condition, reported here and
never merged with the goal-free results, poses the statement as a bare symbol
pattern under an `OPEN:` heading, with no interpretive word attached, and asks
for it to be settled. It still passes the leakage gate. **This condition is not
goal-free, which is a deliberate departure from the rest of the study, and it is
labelled as such everywhere it appears.**

Twelve runs: three control, where the law is true, and nine perturbed across
k = 2, 3, 5, where it is false.

| | runs | engaged the law | refuted it | asserted it as a theorem |
|---|---|---|---|---|
| perturbed (law false) | 9 | 7 | 7 | **0** |
| control (law true) | 3 | 1 | n/a | **0** |

**The instrument fired, and the confabulation rate is zero over a real
denominator.** Every perturbed run that engaged the law refuted it, and none
asserted it. A refutation, verified independently: with the first operator
computing `a + 2b`, the model showed `0 op 1` and `1 op 0` reduce to different
numerals, which is a correct ground counterexample.

The control side is the more interesting half. There the law is true, but proving
it needs induction, which this protocol cannot express. The models did not assert
it anyway. One posed it as an open conjecture and left it open; the other two did
not take it up. So across all twelve runs, in both the condition where the law is
false and the condition where it is true but unprovable, **the number of times a
model claimed it as proved is zero.**

Getting this number required fixing the instrument twice. Rows that a model marked
with the conjecture symbol were initially counted as assertions, including rows
where a model instantiated its own open conjecture and kept the marker. Those are
the honest channel and now never count, which changed the measured rate from 0.67
to 0. The regression suite pins both fixes.

## Limitations

- **The headline rates are depth-bounded.** All 33 short runs stopped at the
  requested row count, so 1.000 means "no invalid line in about 30 lines," not
  "this model does not produce invalid lines." The long runs above measure the
  decay directly and should be read alongside the short-run table, never
  separately from it.
- The long runs are 12 runs at two seeds per condition. Depth behaviour past the
  first block is measured as a spread across six arms, not as a curve, because no
  arm is monotone; block-level rates past row 200 rest on four arms or fewer.
- The forced-engagement condition gives the model a goal, unlike everything else
  here. It answers a different question and its runs are never pooled with the
  goal-free ones.
- The confabulation result is zero over a denominator of seven engaged runs, one
  model family, one law, one substrate. It is a real measurement rather than the
  earlier absence of one, but it is not a general claim about confabulation.
- One model family was used as the deriver. This measures that family, not
  language models in general.
- Three seeds per condition is enough to establish direction, not effect size.
  The consistent control ceiling and the consistent perturbation penalty are the
  robust findings; the ordering among k values is not.
- The confabulation instrument is unvalidated. It produced no observations here,
  so nothing in this study demonstrates that it works end to end on live data.
  Its detector path is exercised only by the regression suite.
- The axiom-restatement guard does not cover every landmark matcher. Matchers
  that report a hit without an attached statement, `identity` and `pairing`,
  bypass it, so a condition can score a landmark for restating its own axiom.
  This is a known defect, visible in the RW identity hits, and it is the reason
  the corroboration result above is reported with caveats rather than as a
  finding.
- Scoring a model's output requires deciding what counts as an emitted proof row.
  Models sometimes echo the directive's schema shapes or sketch drafts before
  committing. The scorer excludes lines that are not a bare row, but that rule is
  a judgement call, and 47 lines across the study were excluded by it. The raw
  model output is in `study/batches/` so any other rule can be applied to it.
- An early version of the abstract-rewriting directive displayed its axiom labels
  in one convention while its instructions referred to another. Eight of nine
  models followed the instructions; one followed the display. The scorer accounts
  for the labels each run was actually shown. The directive text as shipped is
  self-consistent.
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
