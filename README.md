# LOGIS

### Studies on how language models handle mathematics

**Four designs asking one question: when a model does mathematics, is it using the structure or the surface?**

A model that has read the internet can produce correct mathematics for two very
different reasons. It might be working from the rules in front of it, or it might
be recalling something it has seen. On ordinary problems these are impossible to
tell apart, because both produce the same answer.

Every study here is built to force them apart, by constructing situations where
recalling the answer gives a *checkably wrong* result. The four approach it from
different directions.

| | study | the question | status |
|---|---|---|---|
| **generate** | [symbolic-derivation-study](studies/symbolic-derivation-study) | can a model produce sound derivations from rules it has never seen, written in symbols with no meaning? | **results in** |
| **judge** | [trueorplausible-mathlib](studies/trueorplausible-mathlib) | can it tell a real theorem from a near-miss that is one edit away and quietly false? | built, pre-registered, no model runs |
| **discover** | [oeis-link-prediction](studies/oeis-link-prediction) | can it rediscover how mathematicians decided two integer sequences are related, from the raw numbers alone? | built, pre-registered, no training |
| **inspect** | [mandel-interp](studies/mandel-interp) | when a small network learns a fractal, does it find the real mathematics or a lookup table? | built, pre-registered, no training |

## Why they belong together

**Generate and judge are the same experiment from opposite ends.** Both engineer
a case where recall produces a checkable falsehood. `trueorplausible-mathlib`
keeps the world and breaks the sentence: a proved theorem gets one edit that
flips its truth while it still looks like a theorem. `symbolic-derivation-study`
keeps the sentence and breaks the world: the axioms are altered so that
statements a model has memorised as true become false. One measures whether a
model can *tell* sound from unsound; the other whether it can *produce* only
sound work when nothing is checking until the end.

A model can pass one and fail the other, and that dissociation is the point.

**Discover and inspect ask the same question of learned representations rather
than of generated text.** `oeis-link-prediction` withholds every name, formula
and comment and asks whether the bare integers are enough to recover a
relationship a human editor found. `mandel-interp` trains a network on a fractal
and then opens it up to see whether it recovered the quantity mathematicians
actually use, or memorised a boundary.

## What they share

Ground truth is **mechanical in every case**. No human annotators, no model
judging another model. Correctness comes from a proof checker whose soundness is
machine-verified per condition, from Lean-verified falsity, from exact arithmetic
over full sequence data, and from closed-form dynamics. That constraint is the
reason a null result here is still a result: the answer does not depend on
anyone's opinion.

Each study also carries a **shortcut guard**: a way to check that an apparent
success is not obtainable from surface features alone. Beating a surface-only
baseline is a precondition for claiming understanding, not a bonus.

## An honest note on rigour

Three of the four are pre-registered: hypotheses, thresholds, taxonomies and
analysis plans were locked, and the commits that locked them are in this
repository's history and can be checked against the dates results were produced.

`symbolic-derivation-study` was **not** pre-registered. It was built and run
exploratorily, and it shows: five significant defects in the instrument were
found only after data was in hand, and the headline number changed twice as they
were fixed. Every one of those corrections is recorded in its commit history and
its write-up rather than quietly folded in. It should be read as exploratory work
next to three confirmatory designs, and it is a candidate for a locked re-run.

## Layout

```
studies/
  symbolic-derivation-study/   the proof checker, three symbolic substrates,
                               the concept detector, and the completed runs
  trueorplausible-mathlib/     the mutation taxonomy and hash-locked benchmark
  oeis-link-prediction/        the stratified cross-reference benchmark
  mandel-interp/               the dynamics core and probing harness
```

Each study keeps its own README, its own pre-registration where it has one, and
its own tests, and each remains runnable on its own. Their full individual
histories are preserved here, so the pre-registration lock commits are still
verifiable after consolidation.

## License

MIT, per study.
