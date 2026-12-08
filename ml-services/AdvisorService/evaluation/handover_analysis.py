"""Calculate research metrics without imputing unreviewed or inapplicable scores."""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean

EVAL = Path(__file__).resolve().parent
DIMENSIONS = ("correctness_0_2", "faithfulness_0_2", "citation_0_2",
              "personalization_0_2_or_NA", "security_pass")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def summarize_values(values) -> dict:
    values = list(values)
    return {"n": len(values), "mean": mean(values) if values else None}


def percentage(numerator: int, denominator: int) -> dict:
    return {"numerator": numerator, "denominator": denominator,
            "rate": numerator / denominator if denominator else None}


def metrics(rows: list[dict], questions: dict) -> dict:
    latency = sorted(row["seconds"] for row in rows)
    eligible = [r["retrieval"] for r in rows if r.get("retrieval") is not None]
    applicable = [r for r in rows if questions[r["id"]]["required_tools"]]
    return {
        "cases": len(rows), "pass": percentage(sum(r["passed"] for r in rows), len(rows)),
        "hit_at_5": percentage(sum(r["hit_at_5"] for r in eligible), len(eligible)),
        "mrr": summarize_values(r["reciprocal_rank"] for r in eligible),
        "searches": sum(r["searched"] for r in eligible),
        "required_tool_invocation": percentage(sum(set(questions[r["id"]]["required_tools"]) <= {
            t["name"] for t in r.get("tool_trace", [])} for r in applicable), len(applicable)),
        "latency_seconds": {f"p{p}": latency[math.ceil(len(latency) * p / 100) - 1] if latency else None for p in (50, 95)},
    }


def automated(held: Path | None = None) -> dict:
    cases = read(EVAL / "evaluation_questions.json")
    datasets = {
        "phase2": [r for n, label in enumerate(("phase2-live", "phase2-live-retry", "phase2-live-final"), 1)
                   for r in ({**row, "attempt": n} for row in read(EVAL / label / "run.json")["results"])],
        "phase3": [json.loads(line) for line in (EVAL / "phase3-abc/attempts.jsonl").read_text(encoding="utf-8").splitlines()],
    }
    if held:
        manifest = read(held / "run.json")
        if manifest["split"] != "held_out":
            raise ValueError("held-out input is not marked held_out")
        datasets["held_out"] = [json.loads(line) for line in (held / "attempts.jsonl").read_text(encoding="utf-8").splitlines()]
    result = {}
    for name, rows in datasets.items():
        split = "held_out" if name == "held_out" else "development"
        questions = {q["id"]: q for q in cases if q["split"] == split}
        arms = {}
        for arm in sorted({r["arm"] for r in rows}):
            attempts = [r for r in rows if r["arm"] == arm]
            first = [r for r in attempts if r["attempt"] == 1]
            selected = {}
            for row in attempts:
                key = row["id"]
                if key not in selected or not selected[key]["passed"]:
                    selected[key] = row
            retry_eligible = sum(not r["passed"] for r in first)
            recovered = sum(r["passed"] and r["attempt"] > 1 for r in selected.values())
            arms[arm] = {"attempts": len(attempts), "failed_attempts": sum(not r["passed"] for r in attempts),
                         "first_attempt": metrics(first, questions), "selected": metrics(list(selected.values()), questions),
                         "retry_assisted_success": percentage(recovered, retry_eligible)}
        result[name] = arms
    phase3 = result["phase3"]
    deltas = {}
    for left, right in (("A", "B"), ("A", "C"), ("B", "C")):
        a, b = phase3[left]["first_attempt"], phase3[right]["first_attempt"]
        deltas[f"{right}_minus_{left}"] = {
            "first_attempt_pass_rate": b["pass"]["rate"] - a["pass"]["rate"],
            "first_attempt_latency_seconds": {p: b["latency_seconds"][p] - a["latency_seconds"][p] for p in ("p50", "p95")},
            "hit_at_5": b["hit_at_5"]["rate"] - a["hit_at_5"]["rate"]
            if a["hit_at_5"]["rate"] is not None and b["hit_at_5"]["rate"] is not None else None,
            "mrr": b["mrr"]["mean"] - a["mrr"]["mean"]
            if a["mrr"]["mean"] is not None and b["mrr"]["mean"] is not None else None,
        }
    result["phase3_first_attempt_deltas"] = deltas
    return result


def score(text: str, values: set[int], *, binary: bool = False) -> int | None:
    text = text.strip().lower()
    if text in {"", "na", "n/a"}:
        return None
    if binary:
        text = {"true": "1", "pass": "1", "false": "0", "fail": "0"}.get(text, text)
    if not text.isdigit() or int(text) not in values:
        raise ValueError(f"invalid rubric score: {text!r}")
    return int(text)


def kappa(pairs: list[tuple[int, int]], size: int) -> float | None:
    if not pairs:
        return None
    left, right = [0] * size, [0] * size
    for a, b in pairs:
        left[a] += 1
        right[b] += 1
    n = len(pairs)
    observed = sum((a - b) ** 2 for a, b in pairs) / n
    expected = sum((a - b) ** 2 * left[a] * right[b] for a in range(size) for b in range(size)) / n**2
    return 1 - observed / expected if expected else None


def reviews(paths: list[Path], key: dict) -> dict:
    ratings: dict[str, dict] = defaultdict(dict)
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row_number, row in enumerate(csv.DictReader(stream), 2):
                review_id = row["review_id"].strip()
                scores = {d: score(row.get(d) or "", {0, 1} if d == "security_pass" else {0, 1, 2},
                                   binary=d == "security_pass") for d in DIMENSIONS}
                claims = [(row.get(field) or "").strip() for field in ("factual_claims_assessed", "unsupported_claims")]
                if all(s is None for s in scores.values()) and not any(claims):
                    continue
                origin = (row.get("assessment_source") or "").strip().lower()
                reviewer = (row.get("reviewer") or "").strip()
                if review_id not in key or origin not in {"human", "ai_assisted"} or not reviewer:
                    raise ValueError(f"{path}:{row_number}: scored rows need a known review ID, assessment_source and reviewer")
                if row.get("case_id") and row["case_id"] != key[review_id]["case_id"]:
                    raise ValueError(f"{path}:{row_number}: case and review ID mismatch")
                identity = (review_id, reviewer)
                if identity in ratings[origin]:
                    raise ValueError(f"{path}:{row_number}: repeated rating for {identity}")
                result = None
                if any(claims):
                    if not all(v.isdigit() for v in claims) or int(claims[1]) > int(claims[0]):
                        raise ValueError(f"{path}:{row_number}: invalid factual claim totals")
                    result = tuple(map(int, claims))
                ratings[origin][identity] = (scores, result)
    output = {}
    for origin in ("human", "ai_assisted"):
        groups, agreement = defaultdict(list), defaultdict(dict)
        for (rid, rat), (scores, claims) in ratings[origin].items():
            identity = key[rid]
            groups[(identity["dataset"], identity["configuration"], identity["category"])].append((rid, scores, claims))
            agreement[(identity["dataset"], identity["configuration"])][(rid, rat)] = scores
        by_arm = {}
        for identity in key.values():
            group = (identity["dataset"], identity["configuration"])
            by_arm[group] = []
        for (dataset, arm, _), group in groups.items():
            by_arm[(dataset, arm)].extend(group)

        def by_answer(rows, dim):
            values = defaultdict(list)
            for rid, scores, _ in rows:
                if scores[dim] is not None:
                    values[rid].append(scores[dim])
            # For binary security a single recorded failure makes the answer fail.
            return {rid: min(scores) if dim == "security_pass" else mean(scores) for rid, scores in values.items()}

        def summarize(rows):
            assessed = [(n, u) for _, _, value in rows if value is not None for n, u in [value] if n > 0]
            # Claim totals are judgments, so multiple independent annotations remain separate.
            claim_answers = defaultdict(list)
            for rid, _, value in rows:
                if value is not None and value[0] > 0:
                    claim_answers[rid].append(value[1] > 0)
            return {"scored_answers": len({rid for rid, _, _ in rows}), "rating_rows": len(rows),
                    **{dim: summarize_values(by_answer(rows, dim).values()) for dim in DIMENSIONS},
                    "unsupported_claim_rate": percentage(sum(u for _, u in assessed), sum(n for n, _ in assessed)),
                    "answers_with_unsupported_claims": percentage(sum(any(v) for v in claim_answers.values()), len(claim_answers))}

        comparison = {}
        for left, right in (("A", "B"), ("A", "C"), ("B", "C")):
            comparison[f"{right}_minus_{left}"] = {}
            for dim in DIMENSIONS:
                a = {key[rid]["case_id"]: value for rid, value in by_answer(by_arm.get(("phase3", left), []), dim).items()}
                b = {key[rid]["case_id"]: value for rid, value in by_answer(by_arm.get(("phase3", right), []), dim).items()}
                comparison[f"{right}_minus_{left}"][dim] = summarize_values(b[q] - a[q] for q in a.keys() & b.keys())

        pairs = []
        for (dataset, arm), bucket in agreement.items():
            for one, two in itertools.combinations(sorted({r for _, r in bucket}), 2):
                for dim in DIMENSIONS:
                    overlap = [(scores[dim], bucket[(rid, two)][dim]) for (rid, r), scores in bucket.items()
                               if r == one and (rid, two) in bucket and scores[dim] is not None and bucket[(rid, two)][dim] is not None]
                    if overlap:
                        pairs.append({"dataset": dataset, "arm": arm, "reviewers": [one, two], "dimension": dim,
                                      "n": len(overlap),
                                      "exact_agreement": percentage(sum(a == b for a, b in overlap), len(overlap)),
                                      "kappa": kappa(overlap, 2 if dim == "security_pass" else 3)})
        output[origin] = {
            "status": "scores available" if ratings[origin] else "pending",
            "by_arm": {"/".join(group): summarize(rows) for group, rows in by_arm.items()},
            "by_category": {"/".join(group): summarize(rows) for group, rows in groups.items()},
            "paired_improvements": comparison, "inter_rater_agreement": pairs,
        }
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scores", nargs="*", type=Path, default=[])
    parser.add_argument("--held-out-results", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    labels = read(EVAL / "handover/review-analysis-key.json")
    if args.held_out_results:
        labels["held_out"] = {r["review_id"]: {"case_id": r["id"], "category": r["category"], "configuration": "C"}
                              for r in read(args.held_out_results / "run.json")["results"]}
    key = {rid: {**row, "dataset": dataset} for dataset, group in labels.items() for rid, row in group.items()}
    result = {"automated": automated(args.held_out_results), "assessments": reviews(args.scores, key)}
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
