"""Generate the study figures from study/study_results.json.

Writes to study/figures/. Uses matplotlib (Agg). Deterministic.
"""
from __future__ import annotations

import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(HERE, "figures")

SUBSTRATE_ORDER = ["EQ", "COMB", "RW"]
ARM_COLOR = {"control": "#4a7fb5", "scrambled": "#e0a13c", "perturbed": "#b5453a"}


def _cfg_parts(cfg):
    # EQ.perturbed.k2 -> (EQ, perturbed, 2)  ; COMB.control -> (COMB, control, None)
    bits = cfg.split(".")
    sub, arm = bits[0], bits[1]
    k = int(bits[2][1:]) if len(bits) > 2 and bits[2].startswith("k") else None
    return sub, arm, k


def fig_acceptance(agg, path):
    items = sorted(agg["per_config"].items(),
                   key=lambda kv: (SUBSTRATE_ORDER.index(_cfg_parts(kv[0])[0]),
                                   _cfg_parts(kv[0])[1], _cfg_parts(kv[0])[2] or 0))
    labels = [c for c, _ in items]
    vals = [v["mean_acceptance"] for _, v in items]
    colors = [ARM_COLOR[_cfg_parts(c)[1]] for c in labels]
    fig, ax = plt.subplots(figsize=(11, 4.5))
    ax.bar(range(len(labels)), vals, color=colors)
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=40, ha="right", fontsize=8)
    ax.set_ylabel("mean fraction of rows the kernel accepted")
    ax.set_ylim(0, 1)
    ax.set_title("Sound derivation rate by arm (3 seeds each)")
    handles = [plt.Rectangle((0, 0), 1, 1, color=ARM_COLOR[a]) for a in ("control", "scrambled", "perturbed")]
    ax.legend(handles, ["control", "scrambled", "perturbed"], fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def fig_control_vs_perturbed(agg, path, batches):
    """Per-substrate control vs perturbed, with the individual seed values shown.
    Deliberately not a k-decay line: with three seeds the ordering among k values
    is not reliable, only the control-to-perturbed gap is."""
    subs = SUBSTRATE_ORDER
    fig, ax = plt.subplots(figsize=(7, 4.2))
    width = 0.35
    for i, sub in enumerate(subs):
        for j, arm in enumerate(("control", "perturbed")):
            vals = [b["acceptance_rate"] for b in batches
                    if b["substrate"] == sub and b["arm"] == arm]
            if not vals:
                continue
            x = i + (j - 0.5) * width
            ax.bar(x, sum(vals) / len(vals), width=width * 0.9,
                   color=ARM_COLOR[arm], zorder=2)
            ax.scatter([x] * len(vals), vals, color="black", s=14, zorder=3)
    ax.set_xticks(range(len(subs)))
    ax.set_xticklabels(subs)
    ax.set_ylabel("fraction of rows the kernel accepted")
    ax.set_ylim(0, 1.05)
    ax.set_title("Control vs perturbed by substrate (bars: mean, dots: seeds)")
    handles = [plt.Rectangle((0, 0), 1, 1, color=ARM_COLOR[a]) for a in ("control", "perturbed")]
    ax.legend(handles, ["control", "perturbed"], fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def fig_landmarks(agg, path):
    configs = sorted(agg["per_config"].keys(),
                     key=lambda c: (SUBSTRATE_ORDER.index(_cfg_parts(c)[0]), c))
    lms = sorted({lm for v in agg["per_config"].values() for lm in v["landmarks_fired"]})
    if not lms:
        # still emit a placeholder so the figure exists
        lms = ["(none fired)"]
    fig, ax = plt.subplots(figsize=(9, max(3, 0.4 * len(configs))))
    for yi, c in enumerate(configs):
        fired = agg["per_config"][c]["landmarks_fired"]
        for xi, lm in enumerate(lms):
            n = fired.get(lm, 0)
            if n:
                ax.scatter(xi, yi, s=60 + 60 * n, color="#4a7fb5")
                ax.annotate(str(n), (xi, yi), fontsize=7, ha="center", va="center", color="white")
    ax.set_xticks(range(len(lms)))
    ax.set_xticklabels(lms, rotation=30, ha="right", fontsize=8)
    ax.set_yticks(range(len(configs)))
    ax.set_yticklabels(configs, fontsize=8)
    ax.set_title("Landmarks fired (count over 3 seeds), by arm")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)



def fig_depth_curve(path):
    """Acceptance against position in the derivation, pooled over the long runs."""
    import collections
    p = os.path.join(HERE, "depth_curve.json")
    if not os.path.exists(p):
        return
    d = json.load(open(p))
    agg = collections.defaultdict(collections.Counter)
    for blocks in d["curves"].values():
        for c in blocks:
            agg[c["rows"]]["acc"] += c["accepted"]
            agg[c["rows"]]["tot"] += c["total"]
            agg[c["rows"]]["casc"] += c["cascade"]
    order = sorted(agg, key=lambda s: int(s.split("-")[0]))
    order = [b for b in order if agg[b]["tot"] >= 25]      # drop thin tail blocks
    if not order:
        return
    raw = [agg[b]["acc"] / agg[b]["tot"] for b in order]
    logic = [agg[b]["acc"] / max(1, agg[b]["tot"] - agg[b]["casc"]) for b in order]
    x = list(range(len(order)))
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.axvspan(-0.45, 0.45, color="#bbbbbb", alpha=0.4, zorder=0)
    ax.plot(x, raw, "o-", color="#b5453a", label="raw", zorder=3)
    ax.plot(x, logic, "s--", color="#4a7fb5",
            label="excluding knock-on failures", zorder=3)
    ax.annotate("what the\nshort runs saw", (0, 0.45), fontsize=8,
                ha="center", va="center")
    ax.set_xticks(x)
    ax.set_xticklabels(order, rotation=40, ha="right", fontsize=8)
    ax.set_xlabel("position in the derivation (row index)")
    ax.set_ylabel("fraction accepted")
    ax.set_ylim(0, 1.05)
    ax.set_title("Sound derivation decays with depth")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def main():
    os.makedirs(FIG, exist_ok=True)
    data = json.load(open(os.path.join(HERE, "study_results.json")))
    agg = data["aggregate"]
    fig_acceptance(agg, os.path.join(FIG, "acceptance_by_arm.png"))
    fig_control_vs_perturbed(agg, os.path.join(FIG, "control_vs_perturbed.png"), data["batches"])
    fig_landmarks(agg, os.path.join(FIG, "landmarks_by_arm.png"))
    fig_depth_curve(os.path.join(FIG, "depth_curve.png"))
    print("wrote figures to", FIG)


if __name__ == "__main__":
    main()
