"""Paired development comparisons and human–AI agreement on the frozen rubric."""
from __future__ import annotations

import argparse
import itertools
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median, stdev

from quality_data import EVAL, OUT, PRIMARY, SCALES, SEED, audited, csv_file, load_csv, write_json
from quality_judge import MODEL, PROMPT_VERSION, requests, validate

sys.path.insert(0, str(EVAL))
import handover_analysis as original  # reuse accepted operational measures and weighted kappa

ARMS = ("A", "B", "C")
PAIRS = (("A", "B"), ("A", "C"), ("B", "C"))
BINARY_REVIEW_FIELDS = ("critical_error", "security_pass")
OUTCOMES = ("primary", *SCALES, *BINARY_REVIEW_FIELDS, "answer_unsupported")


def average_rank(values):
    ordered = sorted(range(len(values)), key=values.__getitem__)
    result = [0.0] * len(values)
    i = 0
    while i < len(values):
        j = i + 1
        while j < len(values) and values[ordered[i]] == values[ordered[j]]:
            j += 1
        for k in ordered[i:j]:
            result[k] = (i + 1 + j) / 2
        i = j
    return result


def friedman(triads):
    n = len(triads)
    if n < 10:
        return None, None
    ranks = [average_rank(row) for row in triads]
    ties = sum(t**3 - t for row in triads for t in Counter(row).values())
    correction = 1 - ties / (24 * n)
    if not correction:
        return 0.0, 1.0
    q = (sum(sum(column)**2 for column in zip(*ranks)) / n - 12 * n) / correction
    return max(0, q), math.exp(-max(0, q)/2)


def wilcoxon(diffs):
    nonzero = [d for d in diffs if abs(d) > 1e-12]
    if len(diffs) < 2:
        return None, None, None, len(nonzero)
    if not nonzero:
        return 0, 1, 0, 0
    # Doubling midranks keeps the exact sign-permutation distribution integral.
    ranks = [round(r * 2) for r in average_rank([round(abs(x), 10) for x in nonzero])]
    positive, total = sum(r for d, r in zip(nonzero, ranks) if d > 0), sum(ranks)
    counts = {0: 1}
    for r in ranks:
        updated = counts.copy()
        for k, v in counts.items():
            updated[k+r] = updated.get(k+r, 0) + v
        counts = updated
    smaller = min(positive, total-positive)
    p = min(1, 2 * sum(count for k, count in counts.items() if k <= smaller) / 2**len(ranks))
    return smaller / 2, p, (2*positive-total)/total, len(nonzero)


def holm(p_values):
    ranked = sorted(((name, p) for name, p in p_values.items() if p is not None), key=lambda pair: pair[1])
    result, floor = dict.fromkeys(p_values), 0
    for i, (name, p) in enumerate(ranked):
        floor = min(1, max(floor, p * (len(ranked) - i)))
        result[name] = floor
    return result


def bootstrap(diffs):
    if len(diffs) < 2:
        return None, None
    rng = random.Random(SEED)
    resampled = sorted(mean(rng.choices(diffs, k=len(diffs))) for _ in range(10000))
    return resampled[249], resampled[9749]


def audit_scores(path, data, *, packets=None, version=PROMPT_VERSION):
    values = {}
    if not path.exists():
        return values
    source_packets = {rid: sources for rid, sources, _ in (requests(data) if packets is None else packets)}
    for line in path.read_bytes().splitlines():
        r = json.loads(line)
        rid = r["review_id"]
        if rid not in data or rid in values:
            raise ValueError(f"nondevelopment or duplicate score: {rid}")
        if r["model"] != MODEL or r["prompt_version"] != version:
            raise ValueError(f"unexpected evaluator identity for {rid}")
        rating = validate(json.dumps(r["rating"]), data[rid]["raw"]["answer"], source_packets[rid]).model_dump()
        scores = dict(rating["scores"])
        scores["primary"] = mean(scores[k] for k in PRIMARY)
        scores["critical_error"] = int(rating["security_pass"] is False
                                       or any(e["severity"] == "critical" for e in rating["critical_errors"]))
        scores["security_pass"] = None if rating["security_pass"] is None else int(rating["security_pass"])
        n, u = rating["factual_claims_assessed"], rating["unsupported_claims"]
        scores["answer_unsupported"] = int(u > 0) if n else None
        scores.update(assessed=n, unsupported=u)
        values[rid] = scores
    return values


def summary(values, eligible):
    valid = [v for v in values if v is not None]
    return {"eligible_n": eligible, "n": len(valid), "missing_n": eligible-len(valid),
            "mean": mean(valid) if valid else None, "median": median(valid) if valid else None,
            "sd": stdev(valid) if len(valid) > 1 else None}


def compare(data, values):
    dimensions, arms, questions = [], [], {}
    for rid, item in data.items():
        if item["phase"] == "phase3":
            questions.setdefault(item["case"]["id"], {})[item["raw"]["arm"]] = (rid, item)
    counts = original.automated()["phase3"]
    for phase, configs in (("phase2", ("C",)), ("phase3", ARMS)):
        for arm in configs:
            ids = [rid for rid, r in data.items() if r["phase"] == phase and r["raw"]["arm"] == arm]
            for d in OUTCOMES:
                dimensions.append({"phase": phase, "configuration": arm, "dimension": d,
                                   **summary([values.get(rid, {}).get(d) for rid in ids], len(ids)),
                                   "unscored_n": sum(rid not in values for rid in ids),
                                   "na_n": sum(rid in values and values[rid].get(d) is None for rid in ids)})
            n = sum(values.get(rid, {}).get("assessed") or 0 for rid in ids)
            u = sum(values.get(rid, {}).get("unsupported") or 0 for rid in ids)
            primary = summary([values.get(rid, {}).get("primary") for rid in ids], len(ids))
            critical = summary([values.get(rid, {}).get("critical_error") for rid in ids], len(ids))
            operational = counts[arm] if phase == "phase3" else {}
            first = operational.get("first_attempt", {})
            selected = operational.get("selected", {})
            first_pass = first.get("pass", {}).get("numerator")
            final_pass = selected.get("pass", {}).get("numerator")
            arms.append({"phase": phase, "configuration": arm, **primary, "critical_rate": critical["mean"],
                         "critical_n": critical["n"], "unsupported_claims": u, "assessed_claims": n,
                         "unsupported_claim_rate": u/n if n else None,
                         "first_successes": first_pass, "final_successes": final_pass,
                         "retry_recoveries": final_pass-first_pass if phase == "phase3" else None,
                         "p50_s": first.get("latency_seconds", {}).get("p50"),
                         "p95_s": first.get("latency_seconds", {}).get("p95"),
                         "selected_p50_s": selected.get("latency_seconds", {}).get("p50"),
                         "selected_p95_s": selected.get("latency_seconds", {}).get("p95")})
    detail = []
    for q, slots in sorted(questions.items()):
        row = {"case_id": q, "category": slots["A"][1]["case"]["category"]}
        for arm, (rid, item) in slots.items():
            row.update({f"{arm}_review_id": rid, f"{arm}_first_completed": item["first"]["passed"],
                        f"{arm}_final_completed": item["raw"]["passed"], f"{arm}_first_seconds": item["first"]["seconds"],
                        f"{arm}_selected_seconds": item["raw"]["seconds"],
                        **{f"{arm}_{d}": values.get(rid, {}).get(d) for d in OUTCOMES}})
        detail.append(row)
    eligible = len(questions)
    triads = [[row[f"{a}_primary"] for a in ARMS] for row in detail if all(row[f"{a}_primary"] is not None for a in ARMS)]
    statistic, pvalue = friedman(triads)
    stats = [{"test": "Friedman", "dimension": "primary", "comparison": "A/B/C", "n": len(triads),
              "missing_n": eligible-len(triads), "nonzero_n": None, "statistic": statistic, "p": pvalue,
              "holm_p": None, "rank_biserial": None, "mean_difference": None, "ci_low": None, "ci_high": None}]
    for left, right in PAIRS:
        diffs = [row[f"{right}_primary"] - row[f"{left}_primary"] for row in detail
                 if row[f"{left}_primary"] is not None and row[f"{right}_primary"] is not None]
        w, p, effect, n = wilcoxon(diffs)
        lo, hi = bootstrap(diffs)
        stats.append({"test": "Wilcoxon exact sign permutation", "dimension": "primary", "comparison": f"{right}-{left}",
                      "n": len(diffs), "missing_n": eligible-len(diffs), "nonzero_n": n, "statistic": w, "p": p,
                      "holm_p": None, "rank_biserial": effect, "mean_difference": mean(diffs) if diffs else None,
                      "ci_low": lo, "ci_high": hi})
    adjusted = holm({row["comparison"]: row["p"] for row in stats[1:]})
    for row in stats[1:]:
        row["holm_p"] = adjusted[row["comparison"]]
    return arms, dimensions, stats, detail


def score_value(text, binary=False):
    text = (text or "").strip().casefold()
    if text in ("", "na", "n/a"):
        return None
    if binary:
        text = {"yes": "1", "no": "0", "true": "1", "false": "0"}.get(text, text)
    if text not in (("0", "1") if binary else ("1", "2", "3", "4", "5")):
        raise ValueError("human score outside rubric")
    return int(text)


def agreement_pair(pairs, binary=False):
    n = len(pairs)
    if not n:
        return None
    a, b = zip(*pairs)
    x, y = average_rank(a), average_rank(b)
    if n > 1 and len(set(a)) > 1 and len(set(b)) > 1:
        r = sum((i-mean(x))*(j-mean(y)) for i, j in zip(x, y)) / math.sqrt(
            sum((i-mean(x))**2 for i in x) * sum((j-mean(y))**2 for j in y))
    else:
        r = None
    return {"n": n, "exact": sum(i == j for i, j in pairs)/n,
            "within_one": None if binary else sum(abs(i-j) <= 1 for i, j in pairs)/n,
            "mae": mean(abs(i-j) for i, j in pairs),
            "weighted_kappa": original.kappa(pairs if binary else [(i-1, j-1) for i, j in pairs], 2 if binary else 5),
            "spearman": r}


def agreement(data, ai, paths):
    humans = defaultdict(dict)
    for f in paths:
        for row in load_csv(f):
            dims = {d: score_value(row.get(d), binary=d in BINARY_REVIEW_FIELDS)
                    for d in (*SCALES, *BINARY_REVIEW_FIELDS)}
            if all(v is None for v in dims.values()):
                continue
            rid, reviewer = row["review_id"], row["reviewer"].strip()
            if rid not in data or not reviewer or rid in humans[reviewer] or row["case_id"] != data[rid]["case"]["id"]:
                raise ValueError(f"invalid human rating mapping in {f.name}")
            humans[reviewer][rid] = dims
    # Use opaque numbered assessor labels in exported summaries.
    names = {r: f"human_{i}" for i, r in enumerate(sorted(humans), 1)}
    output = []
    for left, right in [*(("ai_assisted", r) for r in humans), *itertools.combinations(humans, 2)]:
        a = ai if left == "ai_assisted" else humans[left]
        b = humans[right]
        for phase in ("phase2", "phase3"):
            for d in (*SCALES, *BINARY_REVIEW_FIELDS):
                pairs = [(a[k][d], b[k][d]) for k in a.keys() & b.keys() if data[k]["phase"] == phase
                         and a[k].get(d) is not None and b[k].get(d) is not None]
                if result := agreement_pair(pairs, d in BINARY_REVIEW_FIELDS):
                    output.append({"phase": phase, "assessment_1": names.get(left, left), "assessment_2": names[right],
                                   "dimension": d, **result})
    return output, len(humans)


def figures(arms, detail, output=OUT):
    from matplotlib import pyplot as plt
    path = output / "figures"
    path.mkdir(exist_ok=True)
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42,
                         "axes.grid": True, "grid.alpha": .22, "axes.axisbelow": True})
    palette = ["#3B6083", "#147D78", "#B95A3A"]
    selected = [a for a in arms if a["phase"] == "phase3"]
    fig, axes = plt.subplots(1, 2, figsize=(8.2, 3.5), layout="constrained")
    for ax, metric, title in zip(axes, ("first_successes", "p95_s"),
                                 ("First-attempt completion", "First-attempt latency, 95th percentile")):
        bars = ax.bar(ARMS, [a[metric] for a in selected], color=palette, width=.58)
        labels = [f"{a[metric]}/47" if metric == "first_successes" else f"{a[metric]:.2f} s" for a in selected]
        ax.bar_label(bars, labels=labels, padding=4)
        ax.set_ylim(0, 55 if metric == "first_successes" else max(a[metric] for a in selected)*1.22)
        ax.set_title(title)
        ax.set_xlabel("Configuration")
        ax.set_ylabel("Responses" if metric == "first_successes" else "Seconds")
    for ext in ("pdf", "png"):
        fig.savefig(path / f"phase3_operational.{ext}", dpi=300)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(5.6, 3.35), layout="constrained")
    vals = [int(a["n"]) for a in selected]
    bars = ax.bar(ARMS, vals, color=palette, width=.58)
    ax.bar_label(bars, labels=[f"{n}/47" for n in vals], padding=4)
    ax.axhline(47, linestyle="--", lw=1, color="#627082")
    ax.set(ylim=(0, 55), ylabel="Schema-valid AI ratings", xlabel="Configuration",
           title="Development quality score coverage")
    for ext in ("pdf", "png"):
        fig.savefig(path / f"phase3_score_coverage.{ext}", dpi=300)
    plt.close(fig)
    common = [r for r in detail if all(r[f"{a}_primary"] is not None for a in ARMS)]
    if common:
        fig, ax = plt.subplots(figsize=(5.6, 3.6), layout="constrained")
        for row in common:
            ax.plot(ARMS, [row[f"{a}_primary"] for a in ARMS], color="#627082", alpha=.22, lw=.8)
        ax.scatter(ARMS, [mean(r[f"{a}_primary"] for r in common) for a in ARMS], color=palette, s=52, zorder=3)
        ax.set(ylim=(.9, 5.18), ylabel="Primary score (1–5)", xlabel="Configuration",
               title=f"AI-assisted quality on matched questions\n{len(common)} of 47 questions scored in all arms")
        for ext in ("pdf", "png"):
            fig.savefig(path / f"phase3_paired_quality.{ext}", dpi=300)
        plt.close(fig)


def export_analysis(output, data, values, *, human=(), plot=False):
    arms, dimensions, stats, detail = compare(data, values)
    for name, rows in (("comparative_quality_summary", arms), ("comparative_dimension_scores", dimensions),
                       ("comparative_statistical_analysis", stats), ("comparative_question_level_results", detail)):
        csv_file(output / f"{name}.csv", rows, list(rows[0]))
    ratings, raters = agreement(data, values, human)
    write_json(output / "human_ai_agreement.json", {"human_reviewers": raters, "measurements": ratings,
                                               "status": "measured" if ratings else "pending_overlap"})
    write_json(output / "analysis_status.json", {"validated_ai_scores": len(values), "total": len(data),
                "phase2_scores": sum(data[k]["phase"] == "phase2" for k in values),
                "phase3_scores": sum(data[k]["phase"] == "phase3" for k in values),
                "matched_primary_triads": stats[0]["n"], "human_reviewers": raters, "held_out_executed": 0})
    if plot:
        figures(arms, detail, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--human", nargs="*", type=Path, default=[])
    parser.add_argument("--figures", action="store_true")
    args = parser.parse_args()
    data, _ = audited()
    values = audit_scores(OUT / "ai_evaluation_results.jsonl", data)
    export_analysis(OUT, data, values, human=args.human, plot=args.figures)


if __name__ == "__main__":
    main()
