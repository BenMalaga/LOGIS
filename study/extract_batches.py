"""Extract deriver batches from the study workflow's result into study/batches/.

Usage: python3 study/extract_batches.py <workflow_output_file.json>
The workflow returns [{id, rows}]; rows is the deriver's raw text. We write each
to study/batches/<id>.txt. Robust to the output file being either the bare result
array or an object with a 'result' field.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BATCHES = os.path.join(HERE, "batches")


def find_result(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        if isinstance(obj.get("result"), list):
            return obj["result"]
        # sometimes result is a JSON string
        r = obj.get("result")
        if isinstance(r, str):
            try:
                return json.loads(r)
            except Exception:
                pass
    raise ValueError("could not find result array")


def main():
    path = sys.argv[1]
    raw = open(path).read()
    obj = json.loads(raw)
    items = find_result(obj)
    os.makedirs(BATCHES, exist_ok=True)
    n = 0
    for it in items:
        if not it or not it.get("rows"):
            print("skip (no rows):", it.get("id") if it else None)
            continue
        out = os.path.join(BATCHES, it["id"] + ".txt")
        with open(out, "w") as f:
            f.write(it["rows"] if isinstance(it["rows"], str) else "\n".join(it["rows"]))
        n += 1
    print(f"wrote {n} batch files to {BATCHES}")


if __name__ == "__main__":
    main()
