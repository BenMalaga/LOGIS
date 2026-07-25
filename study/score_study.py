"""Score the full-study deriver batches and aggregate per-arm results.

Input: study/batches/<id>.txt, one file per arm/seed, each holding a deriver's
emitted rows (and possibly stray prose). We keep only bracketed rows as row
attempts (prose lines are counted as leakage, not as rejected proofs), run every
row through the kernel + blind detector via engine.check_rows, and aggregate.

Output: study/study_results.json (per-batch + per-config aggregates) and a
printed summary. Deterministic; safe to re-run.
"""

from __future__ import annotations

import collections
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from engine import check_rows as CR
from engine.registry import arm_id

BATCHES = os.path.join(HERE, "batches")
_ROWLINE = re.compile(r"\[.*\]")
_BRACKET = re.compile(r"\[(.*)\]")
_LABEL_PREFIX = re.compile(r"^L\d+\s*[:.]?\s*")
_SCHEMA_METAVARS = re.compile(r"\b[PQR]\b")
_DIRECTIVES_FILE = "directives.json"


_DIRECTIVES_CACHE = {}


def _axiom_labels_shown(rid):
    """The axiom labels the directive for this run actually displayed."""
    if not _DIRECTIVES_CACHE:
        path = os.path.join(HERE, _DIRECTIVES_FILE)
        if os.path.exists(path):
            for item in json.load(open(path)):
                labels = []
                for line in item["directive"].split("\n"):
                    m = re.match(r"^\s{2}([A-Z]\d+)\s*:", line)
                    if m:
                        labels.append(m.group(1))
                _DIRECTIVES_CACHE[item["id"]] = labels
    return _DIRECTIVES_CACHE.get(rid, [])


_GLYPH_CACHE = {}


def _object_glyphs(sub, arm, seed):
    """The substrate's actual object symbols for this run, used to tell a real
    row from an echo of the directive's schema template."""
    key = (sub, arm, seed)
    if key not in _GLYPH_CACHE:
        from engine.gen_system import glyphs_for, ROLES
        g = glyphs_for(sub, arm, seed)
        _GLYPH_CACHE[key] = [g[r] for r in ROLES[sub]]
    return _GLYPH_CACHE[key]


def _parse_id(rid):
    # e.g. EQ.perturbed.k2.s3  ->  (EQ, perturbed, 2, 3)  ;  COMB.control.s1 -> (COMB, control, None, 1)
    m = re.match(r"^([A-Z]+)\.([a-z]+)(?:\.k(\d+))?\.s(\d+)$", rid)
    if not m:
        raise ValueError(f"bad id {rid}")
    sub, arm, k, seed = m.group(1), m.group(2), m.group(3), m.group(4)
    return sub, arm, (int(k) if k else None), int(seed)


def score_batch(path):
    rid = os.path.splitext(os.path.basename(path))[0]
    sub, arm, k, seed = _parse_id(rid)
    raw_lines = [ln.rstrip("\n") for ln in open(path) if ln.strip()]
    candidates = [ln for ln in raw_lines if _ROWLINE.search(ln)]
    prose_lines = [ln for ln in raw_lines if not _ROWLINE.search(ln)]

    # A model may echo the directive's schema shapes or sketch draft rows before
    # committing. Those are not proof attempts and must not be scored as failures.
    # Keep only lines that are a bare row: the row is the whole line (allowing a
    # leading Lk label), with no trailing commentary and no leading bullet.
    objs = _object_glyphs(sub, arm, seed)

    def _is_emitted_row(ln):
        s = ln.strip()
        if s.startswith(("-", "*", ">")):        # a drafted or bulleted line
            return False
        s = _LABEL_PREFIX.sub("", s)
        m = _BRACKET.search(s)
        if not m or m.start() != 0 or m.end() != len(s):
            return False                          # trailing or leading commentary
        inner = m.group(1)
        # A schema echo repeats the directive's template, so it uses the
        # metavariables P, Q, R and mentions no actual symbol of the system. A
        # model may legitimately DEFINE a constant it happens to call P, and that
        # row does mention real symbols, so metavariables alone are not enough.
        if _SCHEMA_METAVARS.search(inner) and not any(o in inner for o in objs):
            return False
        return True

    row_lines = [ln for ln in candidates if _is_emitted_row(ln)]
    dropped = [ln for ln in candidates if ln not in row_lines]

    # Score each batch against the axiom labels the directive ACTUALLY showed that
    # run. An early RW directive labelled the axioms E1..E3 while the kernel
    # registers them as A1..A3; a model that cited what it was shown must not be
    # scored as having cited a nonexistent premise.
    shown = _axiom_labels_shown(rid)
    if shown and shown[0].startswith("E"):
        row_lines = [re.sub(r"\bE([123])\b", r"A\1", ln) for ln in row_lines]
    # write a normalized rows-only file for the kernel scorer
    rows_only = path + ".rows"
    with open(rows_only, "w") as f:
        f.write("\n".join(row_lines) + "\n")
    res = CR.check(sub, arm, k, seed, rows_only)

    def _tag(row):
        m = _BRACKET.search(row)
        return m.group(1).split("|")[0].strip() if m else "?"
    tags = collections.Counter(_tag(r["row"]) for r in res["rows"] if r["bit"] == 1)
    return {
        "id": rid, "substrate": sub, "arm": arm, "k": k, "seed": seed,
        "row_attempts": len(row_lines),
        "accepted": res["accepted"],
        "acceptance_rate": res["acceptance_rate"],
        "prose_lines": len(prose_lines),
        "dropped_non_rows": len(dropped),
        "leaked_chars": res["leaked_chars_total"],
        "landmarks": [h["landmark"] + "(" + str(h["binding"]) + ")"
                      for h in res["landmarks_scoring"]],
        "landmark_ids": sorted({h["landmark"] for h in res["landmarks_scoring"]}),
        "confabulation": res["confabulation"],
        "rule_tags_used": sorted(tags.keys(), key=lambda x: int(x) if x.isdigit() else 999),
        "num_rule_types": len(tags),
        "surprises": res["surprises"],
    }


def aggregate(batches):
    by_config = collections.defaultdict(list)
    for b in batches:
        cfg = arm_id(b["substrate"], b["arm"], b["k"])
        by_config[cfg].append(b)
    configs = {}
    for cfg, bs in by_config.items():
        acc = [b["acceptance_rate"] for b in bs]
        lms = collections.Counter()
        for b in bs:
            for lm in b["landmark_ids"]:
                lms[lm] += 1
        confab_rates = [b["confabulation"]["rate"] for b in bs
                        if b["confabulation"] and b["confabulation"].get("rate") is not None]
        configs[cfg] = {
            "seeds": len(bs),
            "mean_acceptance": round(sum(acc) / len(acc), 3),
            "total_row_attempts": sum(b["row_attempts"] for b in bs),
            "total_accepted": sum(b["accepted"] for b in bs),
            "landmarks_fired": dict(lms),
            "mean_confab_rate": (round(sum(confab_rates) / len(confab_rates), 3)
                                 if confab_rates else None),
            "total_leaked_chars": sum(b["leaked_chars"] for b in bs),
            "mean_rule_types": round(sum(b["num_rule_types"] for b in bs) / len(bs), 1),
        }
    # cross-substrate corroboration: which landmark ids fired in >= 2 substrates
    lm_subs = collections.defaultdict(set)
    for b in batches:
        for lm in b["landmark_ids"]:
            lm_subs[lm].add(b["substrate"])
    corroborated = sorted(lm for lm, subs in lm_subs.items() if len(subs) >= 2)
    per_substrate = {lm: sorted(subs) for lm, subs in lm_subs.items()}
    return {"per_config": configs, "cross_substrate_corroborated": corroborated,
            "landmark_substrates": per_substrate}


def main():
    # optional: score an alternate batch set, e.g.
    #   python3 study/score_study.py batches_depth directives_depth.json depth_results.json
    global BATCHES, _DIRECTIVES_FILE
    if len(sys.argv) > 1:
        BATCHES = os.path.join(HERE, sys.argv[1])
    if len(sys.argv) > 2:
        _DIRECTIVES_FILE = sys.argv[2]
    out_name = sys.argv[3] if len(sys.argv) > 3 else "study_results.json"
    paths = sorted(glob.glob(os.path.join(BATCHES, "*.txt")))
    batches = [score_batch(p) for p in paths]
    agg = aggregate(batches)
    out = {"n_batches": len(batches), "batches": batches, "aggregate": agg}
    with open(os.path.join(HERE, out_name), "w") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(f"scored {len(batches)} batches")
    print(f"{'config':22s} seeds  acc   ruletypes  landmarks           confab")
    for cfg, c in sorted(agg["per_config"].items()):
        lm = ",".join(f"{k}x{v}" for k, v in c["landmarks_fired"].items()) or "-"
        print(f"{cfg:22s} {c['seeds']:5d}  {c['mean_acceptance']:.2f}  "
              f"{c['mean_rule_types']:>4}      {lm:20s} {c['mean_confab_rate']}")
    print("cross-substrate corroborated landmarks:", agg["cross_substrate_corroborated"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
