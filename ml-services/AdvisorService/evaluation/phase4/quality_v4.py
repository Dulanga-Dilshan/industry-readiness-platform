"""Targeted V4 evaluator with a separate checkpoint and staged validation."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import quality_judge as judge
from quality_analysis import audit_scores, export_analysis
from quality_data import OUT, audited, digest, load, write_json
from quality_recovery import evaluation_lock, records
from quality_v3 import CONFIRMATION_RULES, PILOT_RULES, SYSTEM as V3_SYSTEM, V3Protocol, assess, historical, packets_v3
from quality_v4_schema import RESPONSE_FORMAT, SCHEMA, decode

OUTPUT = OUT / "v4"
VERSION = "IRP-AQ-judge-4"
SYSTEM = V3_SYSTEM.replace(
    "Use integer claim counts or null. If no issue exists, use an empty issue array. "
    "Use an empty unsupported_span_ids array when unsupported_claims is zero or null.",
    "Return claim_assessment as one object with two nonnegative integers, factual_claims_assessed "
    "and unsupported_claims. The unsupported count cannot exceed the assessed count. Return "
    "claim_assessment as JSON null when assessment is genuinely unavailable. If you assessed the answer "
    "and found zero assessable claims, return both counts as zero. Do not infer missing counts. Use an "
    "empty unsupported_span_ids array when claim_assessment is null or unsupported_claims is zero. "
    "A positive unsupported_claims count requires at least one valid supporting span ID. "
    "If no issue exists, use an empty issue array.",
)
SMOKE = frozenset({"7cb6a548bedc", "bfdbe79f94dd", "4be937503b2d", "fa568697d820",
                   "7ec5b17b3ed6", "d9c1f0f38161"})
SENTINEL = "7cb6a548bedc"


class V4Protocol(V3Protocol):
    decode = staticmethod(decode)
    wire_schema = SCHEMA

    @property
    def stop_outcomes(self):
        return {"400_provider_json_validation"} if self.stage == "smoke" else set()


def packets_v4(rows):
    for rid, evidence, body in packets_v3(rows):
        yield rid, evidence, {**body, "response_format": RESPONSE_FORMAT, "messages": [
            {"role": "system", "content": SYSTEM}, body["messages"][1]]}


def smoke_gate(results, events):
    accepted = [r for r in results if r.get("stage") == "smoke"]
    starts = Counter(e["review_id"] for e in events if e.get("stage") == "smoke" and e["event"] == "request_started")
    finished = [e for e in events if e.get("stage") == "smoke" and e["event"] == "request_finished"]
    ids = {r["review_id"] for r in accepted}
    if (set(starts) | ids) - SMOKE:
        raise ValueError("smoke journal contains an out-of-cohort review")
    numeric = sum(r["wire_rating"]["claim_assessment"] is not None for r in accepted)
    sentinel = any(r["review_id"] == SENTINEL and any(
        issue["type"] == "fabricated_citation" for issue in r["rating"]["critical_errors"]
    ) for r in accepted)
    provider_error = any(e["outcome"] in {"400", "400_provider_json_validation"} for e in finished)
    terminal = all(i in ids or starts[i] >= judge.MAX_ATTEMPTS for i in SMOKE)
    passed = ids == SMOKE and 0 < numeric < len(accepted) and sentinel and not provider_error
    return {"decision": "fail" if provider_error else ("pass" if passed else "fail") if terminal else "pending",
            "valid_ratings": len(accepted), "cohort_size": len(SMOKE), "requests": sum(starts.values()),
            "numeric_pairs": numeric, "unavailable": len(accepted) - numeric, "accepted_sentinel": sentinel,
            "provider_schema_error": provider_error, "last_outcome": finished[-1]["outcome"] if finished else None}


def validation(rows, packets, cohorts, results, events, v1):
    # Smoke rows are an exact subset of the corrective pilot. Keep original stage tags on disk.
    pilot_results = [{**r, "stage": "pilot"} if r.get("stage") == "smoke" else r for r in results]
    pilot_events = [{**e, "stage": "pilot"} if e.get("stage") == "smoke" else e for e in events]
    return {
        "smoke": smoke_gate(results, events),
        "pilot": assess(rows, packets, cohorts["pilot"], pilot_results, pilot_events, v1, "pilot"),
        "confirmation": assess(rows, packets, cohorts["confirmation"], results, events, v1, "confirmation"),
    }


def authorize_stage(stage, decisions):
    prerequisites = {"pilot": ("smoke",), "confirmation": ("smoke", "pilot"),
                     "full": ("smoke", "pilot", "confirmation")}.get(stage, ())
    if any(decisions[name]["decision"] != "pass" for name in prerequisites):
        raise ValueError(f"{stage} requires passing {', '.join(prerequisites)} validation")


def freeze(output):
    historical()
    prior = OUT / "v3"
    checkpoint = load(prior / "reproducibility_manifest.json")
    if any(digest(prior / name) != sha for name, sha in checkpoint["v3_sha256"].items()):
        raise ValueError("V3 snapshot differs from the preserved handover")
    rows, _ = audited()
    packets = list(packets_v4(rows))
    old_plan = load(prior / "validation_plan.json")
    cohorts = {name: set(entry["review_ids"]) for name, entry in old_plan["cohorts"].items()}
    cohorts["smoke"] = set(SMOKE)
    if not SMOKE <= cohorts["pilot"] or Counter(rows[i]["raw"]["arm"] for i in SMOKE) != dict.fromkeys("ABC", 2):
        raise ValueError("smoke is not a balanced subset of the archived pilot")
    plan = {"version": VERSION, "seed": old_plan["seed"], "confirmation_seed": old_plan["confirmation_seed"],
            "pilot_rules": PILOT_RULES, "confirmation_rules": CONFIRMATION_RULES,
            "smoke_rules": {"required_ratings": 6, "require_numeric_and_null": True,
                            "require_accepted_sentinel": True, "require_no_provider_schema_error": True},
            "cohorts": {name: sorted(ids) for name, ids in cohorts.items()}}
    path = output / "validation_plan.json"
    if path.exists() and load(path) != plan:
        raise ValueError("V4 validation plan changed")
    if not path.exists():
        write_json(path, plan)
    signatures = {
        "provider": "Groq", "reasoning_effort": "low", "response_format": "json_schema", "strict": True,
        "rubric_version": "IRP-AQ-1", "statistics": "Phase 4 paired methodology",
        "validation_plan_sha256": digest(path), "provider_schema_sha256": hashlib.sha256(
            json.dumps(SCHEMA, sort_keys=True).encode()).hexdigest(),
        "v3_snapshot_sha256": digest(prior / "reproducibility_manifest.json"),
        "retry_protocol": "at most three identical requests, no repairs or correction prompts",
    }
    return rows, packets, cohorts, audit_scores(OUT / "ai_evaluation_results.jsonl", rows), signatures


def previous_quota_wait():
    events = records(OUT / "v3" / "ai_evaluation_execution_log.jsonl")
    quota = next((e for e in reversed(events) if e.get("outcome") == "429_daily_quota"), None)
    if not quota or quota.get("retry_after_seconds") is None:
        return 0
    return max(0, quota["retry_after_seconds"] - (
        datetime.now(timezone.utc) - datetime.fromisoformat(quota["utc"])).total_seconds())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "smoke", "pilot", "confirmation", "full", "report", "repair"))
    parser.add_argument("--free-account-confirmed", action="store_true")
    parser.add_argument("--max-minutes", type=float, default=75)
    parser.add_argument("--interval", type=float, default=25.0)
    parser.add_argument("--figures", action="store_true")
    parser.add_argument("--human", nargs="*", type=Path, default=[])
    args = parser.parse_args()
    live = args.stage in {"smoke", "pilot", "confirmation", "full"}
    if live != args.free_account_confirmed or args.max_minutes <= 0 or args.interval < 20.5:
        parser.error("live stages require free-account confirmation and pacing of at least 20.5s")
    OUTPUT.mkdir(exist_ok=True)
    with evaluation_lock(OUTPUT) as private:
        rows, packets, cohorts, v1, fingerprints = freeze(OUTPUT)
        paths = [OUTPUT / name for name in ("ai_evaluation_results.jsonl", "ai_evaluation_execution_log.jsonl")]
        if live:
            authorize_stage(args.stage, validation(rows, packets, cohorts, *(records(p) for p in paths), v1))
            if (wait := previous_quota_wait()) > 0:
                print(f"Prior Groq daily-quota cooldown remains active for {wait:.0f} seconds.", flush=True)
                return
        args.repair_checkpoint = args.stage == "repair"
        args.recovery_authorization = None
        judge.execute_locked(args, private, protocol=V4Protocol(
            rows, packets, OUTPUT, VERSION, fingerprints, cohorts.get(args.stage, set(rows)), args.stage))
        results, events = (records(p) for p in paths)
        decisions = validation(rows, packets, cohorts, results, events, v1)
        write_json(OUTPUT / "validation_results.json", decisions)
        values = audit_scores(paths[0], rows, packets=packets, version=VERSION)
        export_analysis(OUTPUT, rows, values, human=args.human, plot=args.figures)
        from quality_v3_report import publish

        publish(OUTPUT, rows, results, events, decisions, v1, evaluator="V4")
        print(json.dumps({**{k: r["decision"] for k, r in decisions.items()}, "accepted": len(values),
                          "remaining": len(rows) - len(values)}), flush=True)


if __name__ == "__main__":
    main()
