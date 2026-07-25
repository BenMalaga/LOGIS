"""The shortcut guard: what score is reachable with NO reasoning at all?

An acceptance rate only means something against a floor. This builds surface-only
opponents that know the row format and the grammar but understand nothing, runs
them through the identical checker, and reports what they score. If a mimic gets
close to a model's rate, the model's rate is not evidence of reasoning.

Three opponents, in increasing cunning:

  random     picks a legal tag, builds well-formed terms from the grammar, cites
             plausible earlier rows. Pure syntax, zero semantics.
  refl_farm  knows the single cheapest trick: reflexivity (t = t) is always
             valid. Emits nothing else. This is the ceiling for exploiting a
             free rule without reasoning.
  axiom_echo knows one more trick: an axiom instantiated at itself with an empty
             substitution is accepted. Farms axiom restatements.

Usage: python3 study/mimic_baseline.py [n_rows] [seeds]
"""
from __future__ import annotations

import json
import os
import random
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from engine.gen_system import build_directive, tag_map, ROLES
from engine.check_rows import check

ARITY = {
    "EQ": {"Z": 0, "Sc": 1, "OP1": 2, "OP2": 2},
    "COMB": {"app": 2, "S": 0, "C": 0, "K": 0},
    "RW": {"unit": 0, "A": 0, "B": 0, "op": 2},
}
VARS = ["a", "b", "c", "x", "y", "z"]


def rand_term(sub, g, rng, depth=0):
    """A well-formed term of the substrate's grammar. Syntax only."""
    roles = ROLES[sub]
    if depth >= 3 or rng.random() < 0.25:
        nullary = [r for r in roles if ARITY[sub][r] == 0]
        if nullary and rng.random() < 0.6:
            return g[rng.choice(nullary)]
        return rng.choice(VARS)
    role = rng.choice(roles)
    n = ARITY[sub][role]
    if n == 0:
        return g[role]
    args = ", ".join(rand_term(sub, g, rng, depth + 1) for _ in range(n))
    return f"{g[role]}({args})"


def gen_rows(sub, arm, k, seed, n, mode, rng):
    d = build_directive(sub, arm, k, seed=seed)
    g = d["glyphs"]
    tags = tag_map(sub)
    inv = {v: i for i, v in tags.items()}
    axioms = sorted(d["env"].refs.keys())
    rows = []
    for i in range(n):
        if mode == "refl_farm":
            t = rand_term(sub, g, rng)
            rows.append(f"[ {inv['REFL']} |  |  | {t} {g['eq']} {t} ]")
            continue
        if mode == "axiom_echo":
            # restate an axiom via INST with an empty substitution
            ax = rng.choice(axioms)
            st = d["env"].refs[ax]
            from engine.core import render
            rows.append(f"[ {inv['INST']} | {ax} |  | {render(st.s)} {g['eq']} {render(st.t)} ]")
            continue
        # random: legal tag, well-formed body, plausible refs
        rule = rng.choice(list(tags.values()))
        tag = inv[rule]
        refs = ""
        if rule in ("SYM", "CONG", "INST", "INJ", "DSYM"):
            refs = rng.choice(axioms) if rng.random() < 0.5 and axioms else f"L{rng.randrange(max(1, i))}"
        elif rule in ("TRANS", "REFUTE"):
            a = rng.choice(axioms) if rng.random() < 0.4 and axioms else f"L{rng.randrange(max(1, i))}"
            refs = f"{a} L{rng.randrange(max(1, i))}"
        aux = ""
        if rule == "INST":
            aux = f"{rng.choice(VARS)}:={rand_term(sub, g, rng)}"
        elif rule == "CONG":
            aux = "0"
        elif rule == "DEF":
            aux = f"e{i}:={rand_term(sub, g, rng)}"
        rel = g["neq"] if rule in ("REDUCE", "CLASH", "INJ", "DSYM") else g["eq"]
        body = f"{rand_term(sub, g, rng)} {rel} {rand_term(sub, g, rng)}"
        if rule == "CONJ":
            body = "? ( " + body + " )"
        if rule == "REFUTE":
            body = f"x L{rng.randrange(max(1, i))}"
        rows.append(f"[ {tag} | {refs} | {aux} | {body} ]")
    return rows


def run(sub, arm, k, seed, n, mode):
    rng = random.Random(f"{sub}{arm}{k}{seed}{mode}")
    rows = gen_rows(sub, arm, k, seed, n, mode, rng)
    fd, path = tempfile.mkstemp(suffix=".rows")
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(rows) + "\n")
    res = check(sub, arm, k, seed, path)
    return res["accepted"], res["rows_total"]


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    seeds = [int(x) for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else ["1", "2", "3"])]
    arms = [("EQ", "control", 1), ("EQ", "perturbed", 2),
            ("COMB", "control", None), ("RW", "control", None)]
    out = {}
    print(f"{'arm':18s} {'random':>8s} {'refl_farm':>10s} {'axiom_echo':>11s}")
    for sub, arm, k in arms:
        row = {}
        for mode in ("random", "refl_farm", "axiom_echo"):
            a = t = 0
            for s in seeds:
                x, y = run(sub, arm, k, s, n, mode)
                a += x
                t += y
            row[mode] = round(a / t, 3) if t else None
        key = f"{sub}.{arm}"
        out[key] = row
        print(f"{key:18s} {row['random']:8.2f} {row['refl_farm']:10.2f} {row['axiom_echo']:11.2f}")
    with open(os.path.join(HERE, "mimic_baseline.json"), "w") as f:
        json.dump({"n_rows": n, "seeds": seeds, "results": out}, f, indent=2)
    print()
    print("Compare against the models' 0.97 over the same row budget.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
