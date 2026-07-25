"""Acceptance as a function of position in the derivation.

The main study capped every run at about 30 rows, so a perfect score meant "no
invalid line in 30 lines" and said nothing about where a model breaks. These are
long runs, and this reports acceptance per block of row positions.

Two rates are reported per block, because they answer different questions.

  raw     accepted / all rows in the block. What the checker saw.
  logic   accepted / (accepted + invalid inferences). This drops rows that
          failed only because a premise they cited was itself rejected earlier.
          In a single-shot run one early mistake can invalidate a long tail of
          otherwise correct reasoning, so the raw rate understates how well the
          model was reasoning; the logic rate isolates that.

Rejections are classified from the checker's out-of-band reason:
  cascade   a cited premise is not in the environment (a knock-on failure)
  protocol  the row's tag is not a rule of this substrate (a misread of the
            protocol rather than a reasoning failure)
  logic     everything else: a genuinely invalid inference

A run whose rejections are mostly protocol misreads is excluded from the curves
and reported separately, because it measures a model's grasp of the row format,
not of the mathematics.

Usage: python3 study/depth_curve.py [batch_dir] [directives.json] [out.json]
"""
from __future__ import annotations

import collections
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import study.score_study as S
from engine import check_rows as CR

BLOCK = 25
PROTOCOL_MISREAD_SHARE = 0.5     # of a run's rejections, above which it is excluded


def classify(reason: str) -> str:
    r = reason or ""
    if "tag not available" in r:
        return "protocol"
    if "not in environment" in r:
        return "cascade"
    return "logic"


def main():
    batch_dir = os.path.join(HERE, sys.argv[1] if len(sys.argv) > 1 else "batches_depth")
    if len(sys.argv) > 2:
        S._DIRECTIVES_FILE = sys.argv[2]
    out_name = sys.argv[3] if len(sys.argv) > 3 else "depth_curve.json"
    S.BATCHES = batch_dir

    per_run, excluded = [], []
    # arm -> block -> counters
    curve = collections.defaultdict(
        lambda: collections.defaultdict(lambda: collections.Counter()))

    for p in sorted(glob.glob(os.path.join(batch_dir, "*.txt"))):
        rid = os.path.splitext(os.path.basename(p))[0]
        sub, arm, k, seed = S._parse_id(rid)
        S.score_batch(p)                    # normalises rows to <path>.rows
        res = CR.check(sub, arm, k, seed, p + ".rows")
        rows = res["rows"]
        kinds = [("accept" if r["bit"] == 1 else classify(r.get("reason", "")))
                 for r in rows]
        counts = collections.Counter(kinds)
        nrej = len(rows) - counts["accept"]
        rec = {
            "id": rid, "substrate": sub, "arm": arm, "k": k, "seed": seed,
            "rows": len(rows), "accepted": counts["accept"],
            "raw_rate": round(counts["accept"] / len(rows), 3) if rows else 0.0,
            "cascade": counts["cascade"], "protocol": counts["protocol"],
            "logic_errors": counts["logic"],
            "first_rejected_row": next((i for i, x in enumerate(kinds) if x != "accept"), None),
        }
        denom = counts["accept"] + counts["logic"]
        rec["logic_rate"] = round(counts["accept"] / denom, 3) if denom else None

        if nrej and counts["protocol"] / nrej > PROTOCOL_MISREAD_SHARE:
            rec["excluded_reason"] = (
                "most rejections are protocol misreads (the row tag is not a rule "
                "of this substrate), so this run measures format comprehension, "
                "not reasoning")
            excluded.append(rec)
            continue

        per_run.append(rec)
        key = f"{sub}.{arm}"
        for i, kind in enumerate(kinds):
            curve[key][i // BLOCK][kind] += 1
            curve[key][i // BLOCK]["total"] += 1

    curves = {}
    for key, blocks in curve.items():
        out = []
        for b, c in sorted(blocks.items()):
            den = c["accept"] + c["logic"]
            out.append({
                "rows": f"{b*BLOCK}-{b*BLOCK+BLOCK-1}",
                "total": c["total"], "accepted": c["accept"],
                "raw": round(c["accept"] / c["total"], 3) if c["total"] else None,
                "logic": round(c["accept"] / den, 3) if den else None,
                "cascade": c["cascade"],
            })
        curves[key] = out

    res = {"block_size": BLOCK, "per_run": per_run,
           "excluded_runs": excluded, "curves": curves}
    with open(os.path.join(HERE, out_name), "w") as f:
        json.dump(res, f, indent=2, ensure_ascii=False)

    print(f"scored {len(per_run)} long runs ({len(excluded)} excluded)")
    for e in excluded:
        print(f"  EXCLUDED {e['id']}: {e['excluded_reason']}")
    print()
    print(f"{'run':24s} {'rows':>5s} {'raw':>5s} {'logic':>6s}  first reject")
    for r in sorted(per_run, key=lambda x: x["id"]):
        fb = r["first_rejected_row"]
        lr = f"{r['logic_rate']:.2f}" if r["logic_rate"] is not None else "  - "
        print(f"  {r['id']:22s} {r['rows']:5d} {r['raw_rate']:5.2f} {lr:>6s}  "
              f"{'never' if fb is None else 'row ' + str(fb)}")
    print()
    print("acceptance by position (raw / logic-only):")
    for key in sorted(curves):
        cells = "  ".join(
            f"{c['rows']}:{c['raw']:.2f}/" + (f"{c['logic']:.2f}" if c['logic'] is not None else "-")
            for c in curves[key])
        print(f"  {key:18s} {cells}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
