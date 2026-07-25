# The surprise register: accepted theorems the ontology did not anticipate

The detector records, separately from its landmark ontology, every accepted
statement above a structural depth threshold that matches no landmark. That
register held 117 entries across the 33 goal-free runs and had never been read.
This note is what is in it.

Distribution by depth: 71 at depth 4, 31 at depth 5, 12 at depth 6, 3 at depth 7.
By substrate: EQ 64, COMB 37, RW 16.

Most entries are ordinary intermediate results: ground arithmetic facts, one-step
consequences, and re-derivations of things the ontology already covers under a
different surface form. Two patterns in the register are worth naming.

## 1. A model built the identity combinator and proved its defining property

In `COMB.scrambled.s3` the glyphs were `✦` for application, `◒` for S, `❖` for K,
`◎` for C. The model had the three axioms and nothing else. It wrote, in order:

```
[ 5 |     | I:=✦(✦(◒,❖),❖) | I ≐ ✦(✦(◒,❖),❖) ]      define I as S K K
[ 3 | L4  | ✦(□,x)         | ✦(✦(✦(◒,❖),❖),x) ≐ ✦(I,x) ]
[ 2 | L6 L3 |              | ✦(I,x) ≐ x ]              I x = x, x free
[ 4 | L7  | x:=◎           | ✦(I,◎) ≐ ◎ ]
...
[ 4 | A1  | x:=I, y:=◒     | ✦(✦(❖,I),◒) ≐ I ]
[ 2 | L27 L28 |            | ✦(✦(✦(❖,I),◒),y) ≐ y ]    (K I) S also acts as identity
```

It introduced a constant of its own, gave it the classical `SKK` body, proved the
universal law `I x = x` with a free variable, instantiated that law, and then
constructed a second and structurally different identity expression `((K I) S)`
and proved that one too.

This is the single most sophisticated artifact in the study, and the landmark
ontology scored none of it, because "introduces a constant and proves a universal
property of it" was not a landmark. That is a blind spot in the ontology, not a
failure of the run.

Two caveats keep this honest. It is one run out of 33: exactly one run in the
whole study introduced a genuinely new constant, so this is an anecdote, not a
rate. And it happened in an unperturbed condition, where the axioms retain their
classical shape even though the glyphs are opaque. A model that knows combinatory
logic can recognise the S and K axioms by their structure regardless of what
symbol is printed, so this particular derivation does not separate reasoning from
structurally guided recall. It demonstrates capability, not provenance.

## 2. Identity elements were found under perturbation too

The scoring landmarks show a left identity for application derived in every COMB
condition, including the perturbed ones where the combinator rule is swapped, and
under six different glyph assignments across seeds. That is the same behaviour as
above but in the arm where the classical shape does not survive, which makes it
the better evidence of the two.

## What this implies for the ontology

The register is doing its job: it caught a real behaviour the frozen ontology
could not see. Adding a landmark for it now would be the wrong move mid-study,
since the ontology is content-hashed precisely so that concepts cannot be added
after looking at the output. The correct path is an ontology version bump plus a
full re-run, with a new landmark defined by structural signature:

    a DEF-introduced constant, followed by an accepted universal statement
    whose only non-variable symbol is that constant.

That is recorded here as the proposed next-version change rather than applied.
