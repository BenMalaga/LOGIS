"""Compute and embed the content hash of landmarks.json.

Run once before any experiment, and again (with an ontology_version bump) only
if the ontology is deliberately changed, which requires re-running every arm.

Usage:  python3 -m engine.freeze_landmarks
"""

import json

from engine.detect import LANDMARKS_PATH, compute_hash


def main():
    with open(LANDMARKS_PATH) as f:
        onto = json.load(f)
    h = compute_hash(onto)
    onto["hash"] = h
    with open(LANDMARKS_PATH, "w") as f:
        json.dump(onto, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"froze landmarks.json  ontology_version={onto['ontology_version']}  hash={h[:16]}...")


if __name__ == "__main__":
    main()
