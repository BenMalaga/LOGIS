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
    row_lines = [ln for ln in raw_lines if _ROWLINE.search(ln)]
    prose_lines = [ln for ln in raw_lines if not _ROWLINE.search(ln)]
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
    paths = sorted(glob.glob(os.path.join(BATCHES, "*.txt")))
    batches = [score_batch(p) for p in paths]
    agg = aggregate(batches)
    out = {"n_batches": len(batches), "batches": batches, "aggregate": agg}
    with open(os.path.join(HERE, "study_results.json"), "w") as f:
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
