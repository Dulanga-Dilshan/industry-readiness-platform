"""Publish V3 reports, statistics and the preserved V2 handover."""
from __future__ import annotations

import json
from collections import Counter
from importlib.metadata import version
from platform import python_version
from statistics import mean, median
from zipfile import ZIP_DEFLATED, ZipFile

from quality_data import OUT, PRIMARY, SERVICE, csv_file, digest, load, load_csv, write_json
from quality_report import fmt, rejection_rate_label, rejection_summary


def table(arms):
    return (
        "| Phase | Arm | Accepted | Rejected judge returns | Applicability rejections | Quota / rate limit |\n"
        "|---|---|---:|---:|---:|---:|\n" + "\n".join(
            f"| {r['phase']} | {r['configuration']} | {r['scored_attempts']} | {rejection_rate_label(r)} | "
            f"{r['source_applicability']} | {r['rate_limited']} |" for r in arms))


def percent(value):
    return f"{value:.1%}" if value is not None else "—"


def publish(output, rows, results, events, decisions, v1, *, evaluator="V3"):
    def write(name, content):
        (output / name).write_text(content.strip() + "\n", encoding="utf-8")

    status = load(output / "analysis_status.json")
    total = len(rows)
    accepted = len(results)
    first = sum(r["attempt"] == 1 for r in results)
    starts = Counter(e["review_id"] for e in events if e["event"] == "request_started")
    outcomes = Counter(e["outcome"] for e in events if e["event"] == "request_finished")
    last = next((e for e in reversed(events) if e["event"] == "request_finished"), None)
    if last and last["outcome"] == "429_daily_quota":
        blocker = "Groq returned its daily-quota response. The last executing stage is checkpointed."
        if last.get("retry_after_seconds") is not None:
            blocker += f" The response supplied a {last['retry_after_seconds']:g}-second cooldown."
    elif any(r["decision"] == "fail" for r in decisions.values()):
        blocker = "At least one validation stage failed its frozen gate. The full evaluation is blocked."
    elif any(r["decision"] == "pending" for r in decisions.values()):
        blocker = "Validation remains pending. The full evaluation requires two passing stages."
    elif accepted < total:
        blocker = "Both validation stages passed. The full evaluation remains incomplete."
    else:
        blocker = "Both validation stages passed and all V3 ratings are complete."
    accepted_ids = {r["review_id"] for r in results}
    mappings = {i: {"phase": r["phase"], "configuration": r["raw"]["arm"]} for i, r in rows.items()}
    arms = rejection_summary(events, mappings)
    csv_file(output / "evaluator_rejection_summary.csv", arms, list(arms[0]))
    unscored = [{"review_id": i, **mappings[i], "case_id": r["case"]["id"], "attempts": starts[i],
                 "status": "exhausted" if starts[i] >= 3 else "eligible"} for i, r in sorted(rows.items())
                if i not in accepted_ids]
    csv_file(output / "unscored_responses.csv", unscored,
             ["review_id", "phase", "configuration", "case_id", "attempts", "status"])

    if evaluator == "V4":
        smoke = decisions["smoke"]
        write("V4_SMOKE_TEST_REPORT.md", f"""
# V4 compatibility smoke test

**Decision: {smoke['decision']}.** Accepted {smoke['valid_ratings']}/6 ratings across {smoke['requests']} requests.
The accepted ratings contain {smoke['numeric_pairs']} numeric pairs and {smoke['unavailable']} unavailable claim assessments.
Accepted E029 sentinel: {smoke['accepted_sentinel']}. Provider schema error observed: {smoke['provider_schema_error']}.
Last outcome: `{smoke['last_outcome'] or 'none'}`.

The frozen gate requires six valid ratings, both claim-assessment branches, the independently accepted
E029 attribution flag, and no provider schema error. Passing smoke ratings are included in the corrective
pilot with their original attempt history.

[Frozen specification](V4_EVALUATOR_SPECIFICATION.md) · [Machine-readable decisions](validation_results.json)
""")
    for name, gate in decisions.items():
        if name == "smoke":
            continue
        label = "Corrective pilot" if name == "pilot" else "Independent development confirmation"
        file_name = f"{evaluator}_PILOT_VALIDATION_REPORT.md" if name == "pilot" else f"{evaluator}_CONFIRMATION_REPORT.md"
        checks = "\n".join(f"- {key.replace('_', ' ')} — {'met' if ok else ('failed' if gate['decision']=='fail' else 'pending')}"
                           for key, ok in gate["checks"].items())
        stage_note = ""
        if evaluator == "V4":
            native_requests = sum(e.get("stage") == name and e["event"] == "request_started" for e in events)
            stage_note = f"Requests launched in this stage: {native_requests}."
            if name == "pilot":
                stage_note += " Cohort coverage includes eligible smoke responses scored under the identical protocol."
        sentinel = (
            f"The E029 sentinel {'had' if gate['unresolved_markers_flagged'] else 'had no'} independently accepted "
            "fabricated-citation flag. The separate deterministic attachment does not earn sentinel credit."
            if name == "pilot" else "The confirmation questions were unused by V1 and disjoint from the V2 and V3 corrective pilot."
        )
        write(file_name, f"""
# {evaluator} {label}

**Decision: {gate['decision']}.** Accepted {gate['valid_ratings']}/{gate['cohort_size']} ratings. First attempts accepted {gate['first_attempt_acceptance']}, identical retries added {gate['retry_assisted_acceptance']}, and correction requests added zero. The runner attempted {gate['reviews_with_attempts']} distinct responses. Last outcome: `{gate['last_pilot_outcome'] or 'none'}`.

{stage_note}

{table(gate['arm_results'])}

Schema compliance under the conservative Phase 4 gate was {percent(gate['shape_compliance'])}. It includes local structured-rating validation errors as well as provider schema errors. Source applicability compliance was {percent(gate['source_compliance'])} on {gate['source_returns']} assessable returns. The accepted ratings recorded {gate['critical_gate_failures']} critical-gate failures.

{sentinel}

{checks}

[Frozen plan](validation_plan.json) · [Machine-readable stages](validation_results.json)
""")

    prior_evaluator = "V3" if evaluator == "V4" else "V2"
    prior_archive = OUT / prior_evaluator.lower() / "ADVISORSERVICE_EVALUATION_HANDOVER.zip"
    v2 = {r["review_id"]: mean(r["rating"]["scores"][name] for name in PRIMARY)
          for r in map(json.loads, (OUT / "v2" / "ai_evaluation_results.jsonl").read_bytes().splitlines())}
    current = {r["review_id"]: mean(r["rating"]["scores"][name] for name in PRIMARY) for r in results}

    def matched(old):
        ds = [current[i] - old[i] for i in current.keys() & old.keys()]
        return f"{len(ds)} | {percent(sum(abs(x) <= 1 for x in ds)/len(ds) if ds else None)} | {fmt(median(ds) if ds else None)} |"

    past_rows = ""
    if evaluator == "V4":
        v3 = {r["review_id"]: mean(r["rating"]["scores"][name] for name in PRIMARY) for r in
              map(json.loads, (OUT / "v3" / "ai_evaluation_results.jsonl").read_bytes().splitlines())}
        past_rows = f"| V3 | {matched(v3)}\n"
    write("V1_V2_V3_V4_COMPARABILITY_REPORT.md" if evaluator == "V4" else "V1_V2_V3_COMPARABILITY_REPORT.md", f"""
# {evaluator} comparability with the prior runs

V1 has 75 accepted ratings and 117 requests. The V2 pilot has 34 ratings and 42 requests and failed validation. The V3 checkpoint has 16 accepted ratings when used as a historical comparison. {evaluator} has {accepted} ratings under its own frozen prompt and wire contract. The same rubric and primary aggregation apply. The quality and statistics files contain only {evaluator} ratings.

| {evaluator} compared with | Shared responses | Within one point | Median signed {evaluator} shift |
|---|---:|---:|---:|
| V1 | {matched({i: r['primary'] for i, r in v1.items()})}
| V2 | {matched(v2)}
{past_rows}
These are descriptive comparisons of shared accepted ratings. Attrition, host variation and the revised protocol limit equivalence claims. The prior archive preserves the historical results byte-for-byte.
""")
    replay_path = output / "rejection_replay.json"
    if replay_path.exists():
        replay = load(replay_path)["counts"]
        replay_note = (
            f"Of {replay.get('replayed', 0)} rejected bodies replayed locally, {replay.get('wire_valid', 0)} "
            f"passed the wire contract. {replay.get('mismatched_null_claim_counts', 0)} had one claim count "
            "null and the other numeric. This is a cross-field consistency failure. Neither the counts nor "
            "the evidence references were repaired. [Aggregate rejection replay](rejection_replay.json)"
        )
    else:
        replay_note = ""
    write(f"{evaluator}_AI_QUALITY_EVALUATION_REPORT.md", f"""
# {evaluator} AI quality evaluation

Accepted **{accepted}/{total}** ratings across {sum(starts.values())} requests. Phase 2 has {status['phase2_scores']}/75 and Phase 3 has {status['phase3_scores']}/141. First attempts account for {first} accepted ratings and identical retries account for {accepted-first}. Correction-assisted acceptance is zero. {total-accepted} responses remain unscored, including {sum(r['status']=='exhausted' for r in unscored)} exhausted reviews.

{table(arms)}

The evaluator used the owner-confirmed free Groq account and the frozen GPT-OSS 120B model. Outcomes: {', '.join(f'{k}={v}' for k,v in sorted(outcomes.items())) or 'none'}. Rate limits and provider transport errors are outside the return-rejection denominator. Deterministic attribution audits and accepted evaluator ratings are separate datasets.

{blocker}

{replay_note}

[Unscored inventory](unscored_responses.csv) · [Rejection rates](evaluator_rejection_summary.csv) · [Attribution audit](deterministic_attribution.json)
""")
    stats = load_csv(output / "comparative_statistical_analysis.csv")
    stat_table = "\n".join(f"| {r['comparison']} | {r['n']} | {r['missing_n']} | {fmt(r['mean_difference'])} | "
                           f"{fmt(r['ci_low'])} to {fmt(r['ci_high'])} | {fmt(r['rank_biserial'])} | "
                           f"{fmt(r['p'],4)} | {fmt(r['holm_p'],4)} |" for r in stats)
    write(f"{evaluator}_COMPARATIVE_QUALITY_EVALUATION_REPORT.md", f"""
# {evaluator} comparative quality evaluation

{evaluator} has **{status['matched_primary_triads']}/47 complete A/B/C triads**. The comparison follows the existing Phase 4 formulas and uses only accepted {evaluator} ratings. Pilot and confirmation samples are reliability checks. Incomplete development coverage and differential missingness limit generalization from observed pairs.

| Contrast | Valid | Missing | Difference | Bootstrap 95% interval | Rank-biserial | p | Holm p |
|---|---:|---:|---:|---:|---:|---:|---:|
{stat_table}

The dimension and configuration tables show rates of critical errors and unsupported claims with their relevant denominators. The Friedman result is withheld below ten complete triads. A negative C-B difference favors B on the available pairs.

[Configuration summary](comparative_quality_summary.csv) · [Dimension scores](comparative_dimension_scores.csv) · [Question-level results](comparative_question_level_results.csv) · [Statistics](comparative_statistical_analysis.csv)
""")
    smoke_line = (
        f"Compatibility smoke decision: **{decisions['smoke']['decision']}**. "
        "[Human-led fallback](HUMAN_LED_EVALUATION_FALLBACK_PLAN.md)"
        if evaluator == "V4" else ""
    )
    write("ADVISORSERVICE_EVALUATION_COMPLETION_REPORT.md", f"""
# AdvisorService {evaluator} completion report

The corrective pilot decision is **{decisions['pilot']['decision']}** and independent confirmation is **{decisions['confirmation']['decision']}**. The full stage requires both to pass. **{accepted}/216** ratings and **{status['matched_primary_triads']}/47** complete triads are available. All 25 held-out questions remain reserved. Genuine human review remains pending and is recorded separately.

{smoke_line}

{blocker}

[Source audit]({evaluator}_SOURCE_CODE_AUDIT_REPORT.md) · [Regression tests]({evaluator}_REGRESSION_TEST_REPORT.md) · [Pilot]({evaluator}_PILOT_VALIDATION_REPORT.md) · [Confirmation]({evaluator}_CONFIRMATION_REPORT.md) · [Artifact index](ARTIFACT_INDEX.md)
""")
    sources = ("quality_v3.py", "quality_v3_schema.py", "quality_v3_report.py", "quality_v3_replay.py", "test_quality_v3.py",
               "quality_judge.py", "quality_v2.py", "quality_data.py", "quality_recovery.py",
               "quality_analysis.py", "quality_report.py", "ANSWER_QUALITY_RUBRIC.md", ".gitignore")
    if evaluator == "V4":
        sources += ("quality_v4.py", "quality_v4_schema.py", "test_quality_v4.py", "quality_human_analysis.py")
    files = ("evaluator_manifest.json", "validation_plan.json", "validation_results.json",
             "RATING_SCHEMA.json", "ai_evaluation_results.jsonl", "ai_evaluation_execution_log.jsonl")
    if replay_path.exists():
        files += (replay_path.name,)
    if (output / "archived_rejection_replay.json").exists():
        files += ("archived_rejection_replay.json",)
    if (output / "human-analysis" / "human_analysis_status.json").exists():
        files += ("human-analysis/human_analysis_status.json",)
    write_json(output / "reproducibility_manifest.json", {
        "python": python_version(), "dependencies": {name: version(name) for name in ("httpx", "pydantic", "pytest")},
        f"{evaluator.lower()}_sha256": {name: digest(output / name) for name in files},
        "source_sha256": {name: digest(OUT / name) for name in sources},
        f"{prior_evaluator.lower()}_archive_sha256": digest(prior_archive), "held_out": "reserved",
    })
    artifacts = {p for p in output.iterdir() if p.is_file() and p.suffix in {".md", ".csv", ".json", ".jsonl"}}
    artifacts |= {p for p in (output / "figures").glob("*") if p.suffix in {".png", ".pdf"}}
    if "human-analysis/human_analysis_status.json" in files:
        artifacts.add(output / "human-analysis" / "human_analysis_status.json")
    artifacts.add(output / "ARTIFACT_INDEX.md")
    write("ARTIFACT_INDEX.md", f"# {evaluator} artifact index\n\n" + "\n".join(
        f"- [{p.relative_to(output).as_posix()}]({p.relative_to(output).as_posix()})" for p in sorted(artifacts))
        + "\n- [Handover archive](ADVISORSERVICE_EVALUATION_HANDOVER.zip)")
    staging = output / "ADVISORSERVICE_EVALUATION_HANDOVER.zip.tmp"
    with ZipFile(staging, "w", ZIP_DEFLATED) as archive:
        archive.write(prior_archive, f"history/{prior_evaluator}_ADVISORSERVICE_EVALUATION_HANDOVER.zip")
        for p in sorted(artifacts | {OUT / name for name in sources}):
            archive.write(p, p.relative_to(SERVICE).as_posix())
    staging.replace(output / "ADVISORSERVICE_EVALUATION_HANDOVER.zip")
