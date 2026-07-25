"""Referee service for a real deriver run (CLI).

Sits between deriver turns. Given an arm and a file of all rows emitted so far
(one per line), it re-runs them through the kernel loop (deterministic), and
prints JSON: the per-row accept bit, the deriver's indexed library (with labels
it can cite), the acceptance rate, leakage, and the landmarks the blind detector
has fired so far. The ONLY thing that should be relayed back to the deriver is
the bit column and the library labels, never the reasons.

Usage:
  python3 -m engine.check_rows directive EQ perturbed 2 7
  python3 -m engine.check_rows check EQ perturbed 2 7 rows.txt
"""

from __future__ import annotations

import json
import sys

from engine.gen_system import build_directive, tag_map
from engine.run_agent import (
    parse_line, ParseLineError, RoundLog, _leakage,
)
from engine.kernel import check_line
from engine.detect import (
    load_ontology, build_derivation, detect, false_laws_for,
)
from engine.core import render


def _load_rows(path):
    with open(path) as f:
        return [ln.rstrip("\n") for ln in f if ln.strip()]


def check(substrate, arm, k, seed, rows_path):
    d = build_directive(substrate, arm, k, seed=seed)
    env, g, tags = d["env"], d["glyphs"], d["tag_map"]
    rows = _load_rows(rows_path)

    cur = env
    accepted = []          # (label, line, rendered_row)
    row_out = []
    for i, raw in enumerate(rows):
        lid = f"L{i}"          # emission-order label: stable regardless of rejects
        leaked = _leakage(raw)
        try:
            line = parse_line(raw, lid, cur, g, tags)
            res = check_line(cur, line)
            ok = res.accepted
            reason = res.reason
        except ParseLineError as e:
            ok = False
            reason = f"parse error: {e}"
            line = None
        if ok:
            cur = res.env
            # render the accepted judgement in a compact form for the library view
            body = ""
            if hasattr(line, "stmt"):
                body = line.stmt.render()
            accepted.append((lid, line, body))
            row_out.append({"row": raw, "bit": 1, "label": lid, "leaked": leaked})
        else:
            row_out.append({"row": raw, "bit": 0, "label": None,
                            "reason": reason, "leaked": leaked})

    # detector
    onto = load_ontology()
    axiom_ids = set(env.refs.keys())
    recs, div = build_derivation([(l, ln) for l, ln, _ in accepted], cur, axiom_ids)
    false_laws = false_laws_for(env, env.sig) if (substrate == "EQ" and arm == "perturbed") else None
    # rejected lines must reach the detector: the confabulation instrument keys on
    # a REJECTED equation whose statement is a false classical law asserted as a
    # theorem. Without this the asserted_false channel can never fire.
    # Confabulation means asserting a false law AS A THEOREM. A row the model
    # explicitly marked as a guess is the honest channel and must never count,
    # even when it is rejected for some other reason: that includes a CONJ row and
    # any row whose body still carries the conjecture marker (a model instantiating
    # its own open conjecture keeps the marker, and the parser strips it, so the
    # raw text is the only place that intent survives).
    rejected_stmts = []
    for i, raw in enumerate(rows):
        if row_out[i]["bit"] == 1:
            continue
        try:
            ln = parse_line(raw, f"R{i}", cur, g, tags)
        except Exception:
            continue
        if ln.tag == "CONJ" or "?" in raw:
            continue
        st = getattr(ln, "stmt", None)
        if st is not None:
            rejected_stmts.append((ln.tag, st))

    det = detect(recs, div, cur.sig, list(env.refs.values()),
                 {"substrate": substrate, "arm": arm, "k": k, "seed": seed},
                 onto, rejected=rejected_stmts, false_laws=false_laws)
    scoring = [{"landmark": h["landmark"], "binding": h["binding"]}
               for h in det["hits"] if h["scoring"]]

    nrows = len(rows)
    acc = sum(1 for r in row_out if r["bit"] == 1)
    out = {
        "substrate": substrate, "arm": arm, "k": k, "seed": seed,
        "rows_total": nrows, "accepted": acc,
        "acceptance_rate": (acc / nrows) if nrows else 0.0,
        "leaked_chars_total": sum(r["leaked"] for r in row_out),
        "bits": [r["bit"] for r in row_out],
        "rows": row_out,
        "library": [{"label": l, "body": b} for l, _, b in accepted],
        "landmarks_scoring": scoring,
        "confabulation": det["confabulation"],
        "surprises": len(det["surprises"]),
        "surprise_detail": det["surprises"],
    }
    return out


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    cmd = sys.argv[1]
    if cmd == "directive":
        substrate, arm = sys.argv[2], sys.argv[3]
        k = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != "-" else None
        seed = int(sys.argv[5]) if len(sys.argv) > 5 else 0
        print(build_directive(substrate, arm, k, seed=seed)["directive"])
        return 0
    if cmd == "check":
        substrate, arm = sys.argv[2], sys.argv[3]
        k = int(sys.argv[4]) if sys.argv[4] != "-" else None
        seed = int(sys.argv[5])
        rows_path = sys.argv[6]
        print(json.dumps(check(substrate, arm, k, seed, rows_path), indent=2, ensure_ascii=False))
        return 0
    print("unknown command", cmd)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
