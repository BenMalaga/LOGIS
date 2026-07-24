"""Run the wellformedness gate on every arm and freeze the report.

Writes systems/wellformed_report.json with one entry per arm plus a content
hash. A run refuses to start unless the arm it needs is present and ok in this
frozen report (see README, Method). Re-run this whenever an arm's axioms change.

Usage:  python3 -m engine.freeze_wellformed
"""

from __future__ import annotations

import hashlib
import json
import os

from engine.registry import arm_specs, make_env, arm_id, TERMINATING
from engine.wellformed import verify_arm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "systems", "wellformed_report.json")


def build_report() -> dict:
    entries = {}
    all_ok = True
    for substrate, arm, k in arm_specs():
        env, meta = make_env(substrate, arm, k)
        aid = arm_id(substrate, arm, k)
        rep = verify_arm(env, aid, expect_terminating=TERMINATING[substrate])
        entries[aid] = rep
        all_ok = all_ok and rep["ok"]
    body = {"all_ok": all_ok, "arms": entries}
    payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    body["hash"] = hashlib.sha256(payload).hexdigest()
    return body


def main():
    report = build_report()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(report, f, indent=2, sort_keys=True)
    print(f"wrote {OUT}")
    print(f"all_ok = {report['all_ok']}  hash = {report['hash'][:16]}...")
    for aid, rep in sorted(report["arms"].items()):
        status = "OK  " if rep["ok"] else "FAIL"
        print(f"  {status} {aid:16s} cp={rep['num_critical_pairs']:2d} "
              f"orth={str(rep['orthogonal'])[0]} {rep['confluence_basis']}")
        if not rep["ok"]:
            for key in ("left_linear_problems", "constructor_free_problems",
                        "confluence_problems", "stress_problems"):
                if rep.get(key):
                    print(f"        {key}: {rep[key][:2]}")
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
