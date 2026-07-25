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
from engine.kernel import check_line, Induct, Case
from engine.detect import (
    load_ontology, build_derivation, detect, false_laws_for,
)
from engine.core import render


def _load_rows(path):
    with open(path) as f:
        return [ln.rstrip("\n") for ln in f if ln.strip()]


def check(substrate, arm, k, seed, rows_path, induction=False):
    d = build_directive(substrate, arm, k, seed=seed, induction=induction)
    env, g, tags = d["env"], d["glyphs"], d["tag_map"]
    rows = _load_rows(rows_path)

    cur = env
    accepted = []          # (label, line, rendered_row)
    row_out = []
    # Structural-induction block state. Rows inside a block are not checked one
    # at a time: they only make sense in the block's context (with the induction
    # hypothesis available and the eigenvariable frozen), so they are buffered
    # and the whole block is checked as a single kernel line when it closes.
    block = None
    for i, raw in enumerate(rows):
        lid = f"L{i}"          # emission-order label: stable regardless of rejects
        leaked = _leakage(raw)

        if induction:
            handled, block, cur, out = _block_step(raw, lid, i, cur, g, tags, block,
                                                   env, accepted, leaked)
            if handled:
                row_out.extend(out)
                continue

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



def _block_step(raw, lid, i, cur, g, tags, block, env, accepted, leaked):
    """Handle one row when structural-induction blocks are enabled.

    Returns (handled, block, cur, row_out_entries). `handled` is False for an
    ordinary row outside a block, which the caller then checks as usual.

    Rows inside a block are buffered rather than checked: they are only
    meaningful with the induction hypothesis in scope and the eigenvariable
    frozen. When the block closes, the parts are assembled into one kernel
    Induct line and checked as a unit; its single verdict is then applied to
    every row of the block, which is the honest reading, since a block either
    establishes its statement or does not.
    """
    # Inside a case, the eigenvariable names are opaque constants, not variables.
    # They must exist in the signature used for PARSING or the model's rows would
    # read them as variables and the kernel would reject sound reasoning.
    penv = cur
    if block is not None and block.get("current"):
        sig = cur.sig
        for nm in block["current"]["eigen"]:
            if not sig.is_symbol(nm):
                sig = sig.with_defined(nm, 0)
        penv = cur.copy(sig=sig)
    try:
        line = parse_line(raw, lid, penv, g, tags)
    except ParseLineError as e:
        if block is None:
            return False, block, cur, []          # let the normal path report it
        block["rows"].append((lid, raw, leaked))
        return True, block, cur, [{"row": raw, "bit": 0, "label": None,
                                   "reason": f"parse error: {e}", "leaked": leaked}]

    tag = line.tag
    if tag == "IND_OPEN":
        if block is not None:
            return True, block, cur, [{"row": raw, "bit": 0, "label": None,
                                       "reason": "a block is already open", "leaked": leaked}]
        block = {"var": line.var, "phi": line.stmt, "cases": [], "current": None,
                 "rows": [(lid, raw, leaked)]}
        return True, block, cur, []          # verdict deferred to the close

    if tag == "IND_CASE":
        if block is None:
            return True, block, cur, [{"row": raw, "bit": 0, "label": None,
                                       "reason": "no block is open", "leaked": leaked}]
        if block["current"] is not None:
            block["cases"].append(block["current"])
        block["current"] = {"head": line.head, "eigen": line.eigen, "lines": []}
        block["rows"].append((lid, raw, leaked))
        return True, block, cur, []          # verdict deferred to the close

    if tag == "IND_CLOSE":
        if block is None:
            return True, block, cur, [{"row": raw, "bit": 0, "label": None,
                                       "reason": "no block is open", "leaked": leaked}]
        if block["current"] is not None:
            block["cases"].append(block["current"])
        sort = next(iter(env.sorts), None)
        out = []
        if sort is None:
            reason = "this substrate declares no inductive sort"
            res_ok = False
        else:
            cases = [Case(c["head"], tuple(c["eigen"]), c["lines"]) for c in block["cases"]]
            ind = Induct(lid, block["var"], sort, block["phi"], cases)
            res = check_line(cur, ind)
            res_ok = res.accepted
            reason = res.reason
            if res_ok:
                cur = res.env
                accepted.append((lid, ind, block["phi"].render()))
        # apply the block's single verdict to every row it contained
        for (blid, braw, bleak) in block["rows"]:
            out.append({"row": braw, "bit": 1 if res_ok else 0,
                        "label": None, "structural": True, "leaked": bleak}
                       if res_ok else
                       {"row": braw, "bit": 0, "label": None,
                        "reason": f"block: {reason}", "leaked": bleak})
        out.append({"row": raw, "bit": 1 if res_ok else 0,
                    "label": lid if res_ok else None,
                    "reason": None if res_ok else f"block: {reason}",
                    "leaked": leaked})
        return True, None, cur, out

    if block is not None:
        # an ordinary row inside a block: buffer it into the open part
        if block["current"] is None:
            return True, block, cur, [{"row": raw, "bit": 0, "label": None,
                                       "reason": "row is inside a block but before any part",
                                       "leaked": leaked}]
        block["current"]["lines"].append(line)
        block["rows"].append((lid, raw, leaked))
        return True, block, cur, []          # verdict deferred to the close

    return False, block, cur, []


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
