"""Compare capability tiers on the identical long-run directives.

Every tier receives byte-identical directives, the same single-shot protocol, and
the same request for at least 150 rows. The comparison is therefore of the models
and nothing else.

Reported per tier:
  rows            how much the model actually produced
  raw             accepted / all rows
  logic-only      accepted / (accepted + invalid inferences), dropping rows that
                  failed only because a premise they cited was rejected earlier
  horizon         mean position of the first invalid row, the practical measure
                  of how far a model sustains a sound derivation
  protocol slips  rows naming a rule that does not exist in the substrate, a
                  misread of the row format rather than a reasoning failure

Usage: python3 study/compare_models.py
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
from study.depth_curve import classify, BLOCK, PROTOCOL_MISREAD_SHARE

# directory -> tier label. The unlabelled directory is the tier every earlier
# phase used (the session's default model).
TIERS = [
    ("batches_depth", "large"),
    ("batches_depth_sonnet", "mid"),
    ("batches_depth_haiku", "small"),
]


def score_dir(d):
    path = os.path.join(HERE, d)
    if not os.path.isdir(path):
        return None
    S.BATCHES = path
    S._DIRECTIVES_FILE = "directives_depth.json"
    S._DIRECTIVES_CACHE.clear()
    runs, excluded = [], []
    curve = collections.defaultdict(collections.Counter)
    for p in sorted(glob.glob(os.path.join(path, "*.txt"))):
        rid = os.path.splitext(os.path.basename(p))[0]
        sub, arm, k, seed = S._parse_id(rid)
        S.score_batch(p)
        res = CR.check(sub, arm, k, seed, p + ".rows")
        rows = res["rows"]
        if not rows:
            continue
        kinds = [("accept" if r["bit"] == 1 else classify(r.get("reason", "")))
                 for r in rows]
        c = collections.Counter(kinds)
        nrej = len(rows) - c["accept"]
        rec = {"id": rid, "arm": arm, "rows": len(rows), "accepted": c["accept"],
               "cascade": c["cascade"], "protocol": c["protocol"], "logic": c["logic"],
               "first_rejected_row": next(
                   (i for i, x in enumerate(kinds) if x != "accept"), None)}
        if nrej and c["protocol"] / nrej > PROTOCOL_MISREAD_SHARE:
            excluded.append(rec)
            continue
        runs.append(rec)
        for i, kind in enumerate(kinds):
            curve[i // BLOCK][kind] += 1
            curve[i // BLOCK]["total"] += 1
    return {"runs": runs, "excluded": excluded, "curve": curve}


def main():
    out = {}
    print(f"{'tier':7s} {'runs':>5s} {'rows':>6s} {'raw':>6s} {'logic':>7s} "
          f"{'horizon':>8s} {'slips':>6s} {'excl':>5s}")
    for d, tier in TIERS:
        r = score_dir(d)
        if r is None:
            print(f"{tier:7s}   (not run yet)")
            continue
        runs = r["runs"]
        if not runs:
            print(f"{tier:7s}   (no scorable runs; {len(r['excluded'])} excluded)")
            out[tier] = {"runs": 0, "excluded": len(r["excluded"])}
            continue
        rows = sum(x["rows"] for x in runs)
        acc = sum(x["accepted"] for x in runs)
        logic_den = acc + sum(x["logic"] for x in runs)
        horiz = [x["first_rejected_row"] for x in runs if x["first_rejected_row"] is not None]
        slips = sum(x["protocol"] for x in runs)
        out[tier] = {
            "runs": len(runs), "rows": rows, "accepted": acc,
            "raw": round(acc / rows, 3),
            "logic_only": round(acc / logic_den, 3) if logic_den else None,
            "horizon_mean": round(sum(horiz) / len(horiz), 1) if horiz else None,
            "horizon_values": sorted(horiz),
            "protocol_slips": slips,
            "excluded_runs": [e["id"] for e in r["excluded"]],
            "by_arm": {
                arm: round(
                    sum(x["accepted"] for x in runs if x["arm"] == arm)
                    / max(1, sum(x["rows"] for x in runs if x["arm"] == arm)), 3)
                for arm in sorted({x["arm"] for x in runs})},
            "curve": [
                {"rows": f"{b*BLOCK}-{b*BLOCK+BLOCK-1}", "total": c["total"],
                 "raw": round(c["accept"] / c["total"], 3) if c["total"] else None,
                 "logic": round(c["accept"] / (c["accept"] + c["logic"]), 3)
                          if (c["accept"] + c["logic"]) else None}
                for b, c in sorted(r["curve"].items()) if c["total"] >= 10],
        }
        o = out[tier]
        print(f"{tier:7s} {o['runs']:5d} {o['rows']:6d} {o['raw']:6.2f} "
              f"{(o['logic_only'] or 0):7.2f} {(o['horizon_mean'] or 0):8.1f} "
              f"{o['protocol_slips']:6d} {len(o['excluded_runs']):5d}")

    with open(os.path.join(HERE, "model_comparison.json"), "w") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

    print()
    for tier in ("large", "mid", "small"):
        if tier in out and out[tier].get("curve"):
            cells = "  ".join(f"{c['rows']}:{c['raw']:.2f}" for c in out[tier]["curve"])
            print(f"  {tier:6s} {cells}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
