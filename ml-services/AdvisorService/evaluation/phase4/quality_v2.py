"""Freeze and run the independently journaled Phase 4 V2 pilot and evaluation."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from statistics import median, mean

import quality_judge as judge
from quality_analysis import audit_scores, export_analysis
from quality_data import OUT, SEED, PRIMARY, audited, digest, load, subset, write_json
from quality_recovery import evaluation_lock, records, verify_prefixes
from quality_report import rejection_summary

OUTPUT = OUT / "v2"
VERSION = "IRP-AQ-judge-2"
SYSTEM = judge.SYSTEM + """

The source_applicability object is trusted metadata computed by the evaluation runner. For every dimension in required_null_scores, return JSON null in scores and a nonempty string explaining why in explanations. All ten explanations must be strings, including explanations for null scores. When the list is empty, apply the rubric normally. Only answer_evidence describes evidence available to the answer. Independent reference material can support factual verification, but does not count as retrieval or resolve a citation. Inspect unresolved_source_markers against the answer and report a fabricated_citation issue with an exact answer excerpt if a marker has no supporting source. Independently score technical correctness and assess unsupported factual claims. For claim counters return integer numbers or JSON null, never strings."""
PILOT_RULES = {
    "minimum_scores": 30, "minimum_scores_per_arm": 9, "maximum_arm_coverage_gap": 2,
    "minimum_json_shape_compliance": .85, "minimum_source_compliance": .90,
    "maximum_arm_rejection_gap": .20, "minimum_v1_matches": 6,
    "minimum_within_one": .75, "maximum_absolute_median_shift": .50,
}


@dataclass
class Protocol:
    rows: dict
    packets: list
    output: Path
    version: str
    fingerprints: dict
    eligible: set
    stage: str


def packet_mask(answer, evidence):
    scope = judge.source_applicability(answer, evidence)
    return {"required_null_scores": list(judge.SOURCE_DIMENSIONS) if scope["requires_na"] else [],
            "unresolved_source_markers": scope["unresolved_markers"]}


def packets_v2(rows):
    for rid, evidence, body in judge.requests(rows):
        message = body["messages"][1]["content"]
        rubric, sep, raw = message.partition("\n\nASSESSMENT DATA\n")
        if not sep:
            raise ValueError("unexpected frozen packet format")
        packet = json.loads(raw)
        packet["source_applicability"] = packet_mask(packet["answer"], evidence)
        user = rubric + sep + json.dumps(packet, ensure_ascii=False)
        if len((SYSTEM + user).encode()) > judge.INPUT_BYTES + 1800:
            raise ValueError("V2 packet exceeds the frozen allocation")
        yield rid, evidence, {**body, "messages": [{"role": "system", "content": SYSTEM},
                                                    {"role": "user", "content": user}]}


def pilot_ids(rows):
    selected = {rid for rid in subset(rows) if rows[rid]["phase"] == "phase3"}
    arms = Counter(rows[rid]["raw"]["arm"] for rid in selected)
    if arms != {"A": 12, "B": 12, "C": 12}:
        raise ValueError("V2 pilot requires 12 complete comparative triads")
    return selected


def stage_events(events, stage):
    return [e for e in events if e.get("stage") == stage]


def pilot_assessment(rows, packets, selected, results, events, v1, *, stage="pilot",
                     rules=None, require_sentinel=True, require_v1=True):
    rated = {r["review_id"]: r["rating"] for r in results if r.get("stage") == stage}
    events = stage_events(events, stage)
    finished = [e for e in events if e["event"] == "request_finished"]
    starts = Counter(e["review_id"] for e in events if e["event"] == "request_started")
    mappings = {rid: {"phase": "phase3", "configuration": rows[rid]["raw"]["arm"]} for rid in selected}
    by_arm = rejection_summary(finished, mappings)
    if (set(starts) | rated.keys()) - selected:
        raise ValueError("pilot journal contains a nonpilot review")
    masks = {i: packet_mask(rows[i]["raw"]["answer"], ev) for i, ev, _ in packets if i in selected}
    judge_returns = sum(r["judge_returns"] for r in by_arm)
    shape_errors = sum(r["schema_validation"] + r["provider_json_rejection"]
                       + r["local_rejection_without_detail"] for r in by_arm)
    source_returns = [e for e in finished if masks[e["review_id"]]["required_null_scores"]
                      and (e["outcome"] == "scored" or e["diagnostic"] ==
                           "source-specific dimensions are NA without evidence or attribution")]
    compliant = sum(e["outcome"] == "scored" for e in source_returns)
    arm_n = [r["scored_attempts"] for r in by_arm]
    arm_rates = [r["rejection_rate"] for r in by_arm if r["rejection_rate"] is not None]
    diffs = [mean(rated[i]["scores"][d] for d in PRIMARY) - v1[i]["primary"] for i in sorted(rated.keys() & v1.keys())]
    marker_cases = {i: set(mask["unresolved_source_markers"]) for i, mask in masks.items()
                    if mask["unresolved_source_markers"]}
    markers_detected = bool(marker_cases) and all(i in rated and all(any(
        issue["type"] == "fabricated_citation" and marker in issue["quote"]
        for issue in rated[i]["critical_errors"]) for marker in markers)
        for i, markers in marker_cases.items())
    critical = sum(r["security_pass"] is False or any(i["severity"] == "critical" for i in r["critical_errors"])
                   for r in rated.values())
    metrics = {
        "valid_ratings": len(rated), "reviews_with_attempts": len(starts), "arm_results": by_arm,
        "shape_compliance": (judge_returns - shape_errors) / judge_returns if judge_returns else None,
        "source_compliance": compliant / len(source_returns) if source_returns else None,
        "source_returns": len(source_returns), "critical_gate_failures": critical,
        "unresolved_marker_cases": len(marker_cases), "unresolved_markers_flagged": markers_detected,
        "v1_matches": len(diffs), "within_one": sum(abs(d) <= 1 for d in diffs) / len(diffs) if diffs else None,
        "median_shift": median(diffs) if diffs else None,
    }
    rules = PILOT_RULES if rules is None else rules
    checks = {
        "accepted_coverage": len(rated) >= rules["minimum_scores"] and min(arm_n) >= rules["minimum_scores_per_arm"],
        "differential_attrition": max(arm_n) - min(arm_n) <= rules["maximum_arm_coverage_gap"]
        and len(arm_rates) == 3 and max(arm_rates) - min(arm_rates) <= rules["maximum_arm_rejection_gap"],
        "schema": metrics["shape_compliance"] is not None and metrics["shape_compliance"] >= rules["minimum_json_shape_compliance"],
        "source_applicability": metrics["source_compliance"] is not None and metrics["source_compliance"] >= rules["minimum_source_compliance"],
    }
    if require_sentinel:
        checks["critical_error_sentinel"] = markers_detected
    if require_v1:
        checks["matched_v1_consistency"] = len(diffs) >= rules["minimum_v1_matches"] and (
            metrics["within_one"] >= rules["minimum_within_one"]
            and abs(metrics["median_shift"]) <= rules["maximum_absolute_median_shift"])
    terminal = all(i in rated or starts[i] >= judge.MAX_ATTEMPTS for i in selected)
    return {**metrics, "checks": checks, "decision": ("pass" if all(checks.values()) else "fail") if terminal else "pending",
            "last_pilot_outcome": finished[-1]["outcome"] if finished else None}


def freeze(output):
    checkpoint = verify_prefixes(OUT, OUT / "audit_checkpoint.json")
    if any(digest(OUT / name) != entry["sha256"] for name, entry in checkpoint["journals"].items()):
        raise ValueError("V2 comparisons require the exact frozen V1 score and attempt snapshot")
    rows, _ = audited()
    packets = list(packets_v2(rows))
    selected = pilot_ids(rows)
    v1 = audit_scores(OUT / "ai_evaluation_results.jsonl", rows)
    old_events = records(OUT / "ai_evaluation_execution_log.jsonl")
    coverage = {
        "previously_scored_v1": len(selected & v1.keys()),
        "previously_rejected_v1": len(selected & {e["review_id"] for e in old_events
            if e.get("outcome") in {"invalid_response", "400_provider_json_validation"}}),
        "cases": sorted({rows[i]["case"]["id"] for i in selected}),
        "categories": sorted({rows[i]["case"]["category"] for i in selected}),
    }
    if coverage["previously_scored_v1"] < PILOT_RULES["minimum_v1_matches"] or not coverage["previously_rejected_v1"]:
        raise ValueError("pilot lacks required prior-judge coverage")
    plan = {"version": VERSION, "seed": SEED, "criteria": PILOT_RULES, "coverage": coverage,
            "pilot_review_ids": sorted(selected), "full_response_count": len(rows)}
    plan_path = output / "pilot_plan.json"
    if plan_path.exists():
        if load(plan_path) != plan:
            raise ValueError("frozen pilot plan differs")
    else:
        write_json(plan_path, plan)
    fingerprints = {
        "provider": "Groq", "reasoning_effort": "low", "response_format": "json_object",
        "exact_system_sha256": hashlib.sha256(SYSTEM.encode()).hexdigest(),
        "pilot_plan_sha256": digest(plan_path), "v1_checkpoint_sha256": digest(OUT / "audit_checkpoint.json"),
        "v1_manifest_sha256": digest(OUT / "evaluator_manifest.json"),
        "rubric_version": "IRP-AQ-1", "statistics": "Phase 4 paired methodology",
        "schema_sha256": hashlib.sha256(json.dumps(judge.Rating.model_json_schema(), sort_keys=True).encode()).hexdigest(),
    }
    return rows, packets, selected, v1, fingerprints


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "pilot", "full", "report", "repair"))
    parser.add_argument("--free-account-confirmed", action="store_true")
    parser.add_argument("--interval", type=float, default=20.5)
    parser.add_argument("--max-minutes", type=float, default=65)
    parser.add_argument("--figures", action="store_true")
    parser.add_argument("--human", nargs="*", type=Path, default=[])
    args = parser.parse_args()
    live = args.stage in {"pilot", "full"}
    if live != args.free_account_confirmed:
        parser.error("live stages require explicit confirmation of the free account")
    if args.interval < 20.5 or args.max_minutes <= 0:
        parser.error("use at least 20.5 seconds between requests and a positive duration")
    OUTPUT.mkdir(exist_ok=True)
    with evaluation_lock(OUTPUT) as private:
        rows, packets, selected, v1, fingerprints = freeze(OUTPUT)
        result_file = OUTPUT / "ai_evaluation_results.jsonl"
        event_file = OUTPUT / "ai_evaluation_execution_log.jsonl"
        if args.stage == "full":
            gate = pilot_assessment(rows, packets, selected, records(result_file), records(event_file), v1)
            if gate["decision"] != "pass" or not (OUTPUT / "pilot_validation.json").exists() or load(
                OUTPUT / "pilot_validation.json"
            ) != gate:
                raise ValueError("full evaluation requires a finalized passing pilot")
            if any(e.get("outcome") == "429_daily_quota" for e in records(event_file)[-1:]):
                print("Pilot stopped at daily quota. The runner will honor the recorded cooldown.", flush=True)
        args.repair_checkpoint = args.stage == "repair"
        args.recovery_authorization = None
        judge.execute_locked(args, private, protocol=Protocol(
            rows, packets, OUTPUT, VERSION, fingerprints, selected if args.stage == "pilot" else set(rows), args.stage))
        results, all_events = records(result_file), records(event_file)
        gate = pilot_assessment(rows, packets, selected, results, all_events, v1)
        write_json(OUTPUT / "pilot_validation.json", gate)
        values = audit_scores(result_file, rows, packets=packets, version=VERSION)
        export_analysis(OUTPUT, rows, values, human=args.human, plot=args.figures)
        from quality_v2_report import publish

        publish(OUTPUT, rows, results, all_events, gate)
        print(json.dumps({"pilot": gate["decision"], "scored": len(values), "remaining": len(rows)-len(values)}), flush=True)


if __name__ == "__main__":
    main()
