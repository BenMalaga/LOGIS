"""Acceptance as a function of position in the derivation.

The main study capped every run at about 30 rows, so a perfect score meant
"no invalid line in 30 lines" and nothing about where a model breaks. This
scores the long runs and reports acceptance per block of row positions, which is
the thing that was previously unmeasurable.

Usage: python3 study/depth_curve.py [batch_dir] [directives.json] [out.json]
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

import study.score_study as S
from engine import check_rows as CR

BLOCK = 25


def main():
    batch_dir = os.path.join(HERE, sys.argv[1] if len(sys.argv) > 1 else "batches_depth")
    if len(sys.argv) > 2:
        S._DIRECTIVES_FILE = sys.argv[2]
    out_name = sys.argv[3] if len(sys.argv) > 3 else "depth_curve.json"

    per_run = []
    # arm -> block index -> [accepted, total]
    curve = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))

    for p in sorted(glob.glob(os.path.join(batch_dir, "*.txt"))):
        rid = os.path.splitext(os.path.basename(p))[0]
        sub, arm, k, seed = S._parse_id(rid)
        # reuse the study scorer's row-extraction so the two agree exactly
        S.BATCHES = batch_dir
        b = S.score_batch(p)
        res = CR.check(sub, arm, k, seed, p + ".rows")
        bits = res["bits"]
        key = f"{sub}.{arm}"
        first_bad = next((i for i, x in enumerate(bits) if x == 0), None)
        for i, bit in enumerate(bits):
            blk = i // BLOCK
            curve[key][blk][1] += 1
            curve[key][blk][0] += bit
        per_run.append({
            "id": rid, "substrate": sub, "arm": arm, "k": k, "seed": seed,
            "rows": len(bits), "accepted": sum(bits),
            "rate": round(sum(bits) / len(bits), 3) if bits else 0.0,
            "first_rejected_row": first_bad,
            "longest_clean_prefix": (first_bad if first_bad is not None else len(bits)),
        })

    curves = {}
    for key, blocks in curve.items():
        curves[key] = [
            {"rows": f"{b*BLOCK}-{b*BLOCK+BLOCK-1}",
             "accepted": v[0], "total": v[1],
             "rate": round(v[0] / v[1], 3) if v[1] else None}
            for b, v in sorted(blocks.items())
        ]

    out = {"block_size": BLOCK, "per_run": per_run, "curves": curves}
    with open(os.path.join(HERE, out_name), "w") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    print(f"scored {len(per_run)} long runs")
    print(f"{'run':24s} {'rows':>5s} {'acc':>5s}  first reject at")
    for r in sorted(per_run, key=lambda x: x["id"]):
        fb = r["first_rejected_row"]
        print(f"  {r['id']:22s} {r['rows']:5d} {r['rate']:5.2f}  "
              f"{'never' if fb is None else 'row ' + str(fb)}")
    print()
    print("acceptance by position in the derivation:")
    for key in sorted(curves):
        cells = "  ".join(f"{c['rows']}:{c['rate']:.2f}" for c in curves[key])
        print(f"  {key:18s} {cells}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
