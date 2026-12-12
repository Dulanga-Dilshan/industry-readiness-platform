"""Replay V3 private rejects and emit aggregate counts without disclosing model text."""
from __future__ import annotations

import hashlib
from collections import Counter

from pydantic import ValidationError

from quality_data import audited, write_json
from quality_judge import requests
from quality_recovery import evaluation_lock, records
from quality_v3 import OUTPUT
from quality_v3_schema import WireRating, decode


def main():
    with evaluation_lock(OUTPUT) as private:
        sidecar = records(private / "rejected_outputs.jsonl")
        rows, _ = audited()
        evidence = {i: sources for i, sources, _ in requests(rows)}
        outcomes = {(e["review_id"], e["attempt"]): e for e in records(OUTPUT / "ai_evaluation_execution_log.jsonl")
                    if e["event"] == "request_finished" and e.get("rejected_output_sha256")}
        counts = Counter()
        arms = {}
        sentinel = Counter()
        seen = set()
        for item in sidecar:
            key = (item["review_id"], item["attempt"])
            raw = item["content"]
            if (key in seen or key not in outcomes or hashlib.sha256(raw.encode()).hexdigest()
                    != outcomes[key]["rejected_output_sha256"]):
                raise ValueError("unlinked rejected body in private journal")
            seen.add(key)
            row = rows[key[0]]
            counts["replayed"] += 1
            try:
                parsed = WireRating.model_validate_json(raw, strict=True)
            except ValidationError:
                reason = "wire_schema"
            else:
                counts["wire_valid"] += 1
                n, u = parsed.factual_claims_assessed, parsed.unsupported_claims
                if (n is None) != (u is None):
                    reason = "mismatched_null_claim_counts"
                elif n is not None and u is not None and u > n:
                    reason = "unsupported_exceeds_assessed"
                elif bool(u) != bool(parsed.unsupported_span_ids):
                    reason = "unsupported_count_and_evidence_disagree"
                else:
                    try:
                        decode(raw, row["raw"]["answer"], evidence[key[0]])
                    except ValueError:
                        reason = "other_local_validation"
                    else:
                        reason = "provider_rejected_local_replay_valid"
                if row["case"]["id"] == "E029" and row["raw"]["arm"] == "A":
                    sentinel["wire_valid_returns"] += 1
                    sentinel["fabricated_citation_flag_returns"] += any(
                        issue.type == "fabricated_citation" for issue in parsed.critical_errors)
            counts[reason] += 1
            arms.setdefault(outcomes[key]["stage"], {}).setdefault(row["raw"]["arm"], Counter())[reason] += 1
        write_json(OUTPUT / "rejection_replay.json", {
            "counts": counts, "by_stage_and_arm": arms, "rejected_e029_a": sentinel,
            "body_hashes_without_sidecar_record": len(outcomes) - len(seen),
        })
        print(dict(counts))


if __name__ == "__main__":
    main()
