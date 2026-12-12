"""Compute Phase 3 paired comparisons from genuine blinded human-review CSVs."""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean

from quality_analysis import BINARY_REVIEW_FIELDS, compare, score_value
from quality_data import PRIMARY, SCALES, audited, csv_file, load_csv, write_json


def paired_human_values(data, paths):
    """Use the same complete reviewers within each question's three responses."""
    responses = defaultdict(dict)
    dimensions = (*SCALES, *BINARY_REVIEW_FIELDS)
    for path in paths:
        for row in load_csv(path):
            rid = row["review_id"]
            scores = {d: score_value(row.get(d), binary=d in BINARY_REVIEW_FIELDS) for d in dimensions}
            if all(value is None for value in scores.values()):
                continue
            reviewer = row["reviewer"].strip()
            if rid not in data or row["case_id"] != data[rid]["case"]["id"] or not reviewer:
                raise ValueError("unknown review/case pair or missing reviewer code")
            if data[rid]["phase"] != "phase3" or any(scores[d] is None for d in PRIMARY):
                continue
            if reviewer in responses[rid]:
                raise ValueError("duplicate ratings from one reviewer for one response")
            scores["primary"] = mean(scores[d] for d in PRIMARY)
            responses[rid][reviewer] = scores
    groups = defaultdict(dict)
    for rid, item in data.items():
        if item["phase"] == "phase3":
            groups[item["case"]["id"]][item["raw"]["arm"]] = rid
    values = {}
    coverage = []
    for case, group in sorted(groups.items()):
        arm_records = [responses[group[arm]] for arm in "ABC"]
        shared = set.intersection(*(set(group_raters) for group_raters in arm_records))
        coverage.append({"case_id": case, "matched_reviewers": len(shared)})
        for rid in group.values():
            if not shared:
                continue
            accepted = [responses[rid][r] for r in sorted(shared)]
            values[rid] = {}
            for d in (*dimensions, "primary"):
                applicable = [r[d] for r in accepted if r[d] is not None]
                values[rid][d] = mean(applicable) if applicable else None
    return values, coverage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviews", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data, _ = audited()
    values, coverage = paired_human_values(data, args.reviews)
    arms, dimensions, statistics, questions = compare(data, values)
    args.output.mkdir(parents=True, exist_ok=True)
    exports = {
        "question_reviewer_coverage": coverage,
        "human_arm_summary": [row for row in arms if row["phase"] == "phase3"],
        "human_dimension_scores": [row for row in dimensions if row["phase"] == "phase3"],
        "human_paired_statistics": statistics,
        "human_question_scores": questions,
    }
    for name, table in exports.items():
        csv_file(args.output / f"{name}.csv", table, list(table[0]))
    write_json(args.output / "human_analysis_status.json", {
        "assessment": "genuine_human", "status": "analyzed" if values else "pending",
        "matched_triads": sum(row["matched_reviewers"] > 0 for row in coverage),
        "rated_responses": len(values), "possible_triads": len(coverage),
    })


if __name__ == "__main__":
    main()
