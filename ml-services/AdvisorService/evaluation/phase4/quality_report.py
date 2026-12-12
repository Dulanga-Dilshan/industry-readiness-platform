"""Publish the research snapshot after the judge has stopped writing."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
from collections import Counter
from datetime import datetime, timedelta, timezone
from zipfile import ZIP_DEFLATED, ZipFile

from quality_data import EVAL, OUT, SEED, SERVICE, csv_file, digest, load, load_csv, write_json
from quality_recovery import evaluation_lock, verify_prefixes


def fmt(value, places=3):
    return f"{float(value):.{places}f}" if value not in (None, "") else "—"


def rejection_rate_label(row):
    if not row["judge_returns"]:
        return "—"
    return f"{row['rejected_attempts']}/{row['judge_returns']} ({row['rejection_rate']:.1%})"


def write(name, content):
    (OUT / name).write_text(content.strip() + "\n", encoding="utf-8")


def rejection_summary(events, mappings):
    cohorts = {(m["phase"], m["configuration"]): Counter() for m in mappings.values()}
    for event in events:
        if event["event"] != "request_finished":
            continue
        mapping = mappings[event["review_id"]]
        counts = cohorts[mapping["phase"], mapping["configuration"]]
        counts["finished"] += 1
        outcome = event["outcome"]
        diagnostic = event.get("diagnostic")
        if outcome == "invalid_response":
            if diagnostic == "source-specific dimensions are NA without evidence or attribution":
                bucket = "source_applicability"
            elif diagnostic in ("an issue excerpt does not occur in the answer", "invalid evidence span reference",
                                "attribution issue lacks an unresolved marker in the cited span"):
                bucket = "answer_excerpt_mismatch"
            elif isinstance(diagnostic, list) and diagnostic:
                bucket = "schema_validation"
            else:
                bucket = "local_rejection_without_detail"
        elif outcome == "400_provider_json_validation":
            bucket = "provider_json_rejection"
        elif outcome == "scored":
            bucket = "scored"
        elif outcome.startswith("429"):
            bucket = "rate_limited"
        else:
            bucket = "other_provider_or_transport"
        counts[bucket] += 1
    rows = []
    rejection_types = ("source_applicability", "answer_excerpt_mismatch", "schema_validation",
                       "local_rejection_without_detail", "provider_json_rejection")
    for (phase, arm), counts in sorted(cohorts.items()):
        rejected = sum(counts[name] for name in rejection_types)
        judge_returns = rejected + counts["scored"]
        rows.append({"phase": phase, "configuration": arm, "finished_attempts": counts["finished"],
                     "scored_attempts": counts["scored"], **{name: counts[name] for name in rejection_types},
                     "rejected_attempts": rejected, "judge_returns": judge_returns,
                     "rejection_rate": rejected / judge_returns if judge_returns else None,
                     "rate_limited": counts["rate_limited"],
                     "other_provider_or_transport": counts["other_provider_or_transport"]})
    return rows


def report(platform_build: str):
    progress = load(OUT / "analysis_status.json")
    manifest = load(OUT / "evaluator_manifest.json")
    results = [json.loads(s) for s in (OUT / "ai_evaluation_results.jsonl").read_bytes().splitlines()]
    events = [json.loads(s) for s in (OUT / "ai_evaluation_execution_log.jsonl").read_bytes().splitlines()]
    if len(results) != progress["validated_ai_scores"]:
        raise ValueError("analysis and score journal differ; run analysis after the judge stops")
    outcomes = Counter(e["outcome"] for e in events if e["event"] == "request_finished")
    starts = [e for e in events if e["event"] == "request_started"]
    attempts = Counter(e["review_id"] for e in starts)
    last_by_review = {e["review_id"]: e["outcome"] for e in events if e["event"] == "request_finished"}
    mappings = load(OUT / "human_review_mapping.json")
    checkpoint = verify_prefixes(OUT, OUT / "resume_checkpoint.json")
    verify_prefixes(OUT, OUT / "audit_checkpoint.json")
    new_ratings = len(results) - checkpoint["accepted_ratings"]
    rejection_rows = rejection_summary(events, mappings)
    csv_file(OUT / "evaluator_rejection_summary.csv", rejection_rows, list(rejection_rows[0]))
    rejection_table = "\n".join(
        f"| {row['phase']} | {row['configuration']} | {rejection_rate_label(row)} | "
        f"{row['source_applicability']} | {row['answer_excerpt_mismatch']} | "
        f"{row['schema_validation']} | {row['local_rejection_without_detail']} | {row['provider_json_rejection']} | "
        f"{row['rate_limited']} | {row['other_provider_or_transport']} |"
        for row in rejection_rows)
    baseline_a = next(row for row in rejection_rows if (row["phase"], row["configuration"]) == ("phase3", "A"))
    accepted = {r["review_id"] for r in results}
    outstanding = [{"review_id": rid, "phase": item["phase"], "case_id": item["case_id"],
                    "configuration": item["configuration"], "attempts": attempts[rid],
                    "last_outcome": last_by_review.get(rid, ""),
                    "status": "retry_limit_reached" if attempts[rid] >= manifest["max_requests_per_review"]
                    else "eligible_to_resume"}
                   for rid, item in sorted(mappings.items()) if rid not in accepted]
    csv_file(OUT / "unscored_responses.csv", outstanding,
             ["review_id", "phase", "case_id", "configuration", "attempts", "last_outcome", "status"])
    missing = progress["total"] - len(results)
    status = "completed" if not missing else "partial"
    phase2, phase3 = progress["phase2_scores"], progress["phase3_scores"]
    arm_summaries = load_csv(OUT / "comparative_quality_summary.csv")
    phase2_summary = next(row for row in arm_summaries if row["phase"] == "phase2")
    models = Counter(r["model"] for r in results)
    fingerprints = {r["model_revision"] for r in results if r["model_revision"]}
    usage = sum((r.get("usage") or {}).get("total_tokens", 0) for r in results)
    cached = sum(((r.get("usage") or {}).get("prompt_tokens_details") or {}).get("cached_tokens", 0) for r in results)
    colombo = timezone(timedelta(hours=5, minutes=30))
    clock = [datetime.fromisoformat(e["utc"]).astimezone(colombo).strftime("%Y-%m-%d %H:%M:%S")
             for e in events if e.get("utc")]
    window = f"{min(clock)} to {max(clock)} (Sri Lanka time)" if clock else "no live evaluation requests"
    last = next((e.get("outcome") for e in reversed(events) if e["event"] == "request_finished"), "none")
    if last == "429_daily_quota":
        remaining = "The last request reached the free account’s daily quota. Remaining eligible responses can resume from the journal when the quota resets."
        retry_after = next(e.get("retry_after_seconds") for e in reversed(events) if e["event"] == "request_finished")
        if retry_after is not None:
            remaining += f" Groq supplied a retry-after interval of {retry_after:g} seconds at the time of rejection."
    elif last in {"400", "401", "402", "403", "404"}:
        remaining = f"The provider stopped the run with HTTP {last}. Resolve the endpoint, access or billing condition before resuming."
    elif missing:
        remaining = "The exported CSVs mark the unscored cases explicitly. Resume eligible cases using the existing checkpoint. Cases at the retry limit require a documented protocol decision."
    else:
        remaining = "All saved development responses have a schema-valid AI-assisted rating."
    reached_limit = sum(r["status"] == "retry_limit_reached" for r in outstanding)
    diagnosed = Counter(str(e["diagnostic"]) for e in events if isinstance(e.get("diagnostic"), str)
                        and e["outcome"] == "invalid_response")
    na_rejections = diagnosed.get("source-specific dimensions are NA without evidence or attribution", 0)
    write("AI_QUALITY_EVALUATION_REPORT.md", f"""
# AI-assisted answer-quality evaluation

**Run status: {status}.** The frozen judge returned valid scores for **{len(results)}/216** responses, including **{phase2}/75** in Phase 2 and **{phase3}/141** in Phase 3. **{missing}** remain unscored. {remaining}

The resumed run added **{new_ratings}** valid ratings from {len(starts) - checkpoint["requests_started"]} requests. The original {checkpoint["accepted_ratings"]} ratings and earlier attempt records were verified against their checkpoint hashes.

The judge used GPT-OSS 120B through Groq on the owner-confirmed free account. It received blinded question-answer packets with the frozen assessment criteria, archived evidence and separate reference excerpts. The labelling and source context may still make arm identity inferable. The request configuration was temperature 0, low reasoning effort and at most 2,200 completion tokens. Packet order is seeded with {SEED}. The provider returned {", ".join(f'{m} for {n} accepted responses' for m, n in models.items()) or 'no model identifiers'} and {len(fingerprints)} distinct system fingerprints. Each accepted response records its fingerprint in the raw journal when the provider supplied one.

| Measure | Value |
|---|---:|
| Requests started | {len(starts)} |
| Retry requests started | {sum(e["attempt"] > 1 for e in starts)} |
| Scores accepted on first attempt | {sum(r["attempt"] == 1 for r in results)} |
| Scores accepted after retries | {sum(r["attempt"] > 1 for r in results)} |
| Schema-valid accepted results | {len(results)} |
| Journaled completed requests | {sum(outcomes.values())} |
| Recorded token usage on accepted results | {usage} |
| Cached prompt tokens on accepted results | {cached} |
| Estimated reference cost for one pass at published developer rates | US${manifest["estimated_base_usd_at_developer_rates"]:.2f} |

Execution window: {window}.

| Request outcome | Attempts |
|---|---:|
{chr(10).join(f'| `{k}` | {v} |' for k, v in sorted(outcomes.items())) or '| No provider outcome registered | 0 |'}

Scores were validated for shape, ranges, applicability and answer excerpts. Failed requests and rejected responses remain in the execution journal. Among the unscored cases, {reached_limit} reached the three-attempt limit. At least {na_rejections} invalid responses assigned a source-specific score without evidence or attribution. Earlier requests captured outcome classes only. The missing ratings may differ systematically from accepted ratings. No scores were imputed. The evaluator differs from the Phase 3 generator and from the smaller GPT-OSS checkpoint used for some Phase 2 responses.

## Rejection analysis

The rejection rate is rejected judge returns divided by accepted plus rejected judge returns. Provider JSON-constraint failures count as rejected returns. Rate limits and other provider or transport errors are counted separately. Each attempt contributes once, so a response with retries can contribute multiple attempts.

| Phase | Arm | Rejected / returns | Source applicability | Answer excerpt | Schema | Local without detail | Provider JSON | Rate limit | Other provider or transport |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
{rejection_table}

Configuration A had {baseline_a['source_applicability']} confirmed failures where the judge assigned a groundedness or citation score to an answer without a source packet or recognized source attribution. This is an applicability failure. The judge can still assess technical correctness independently using the reference evidence. Excerpt failures occur when a quoted issue cannot be found in the generated answer. Schema failures include invalid field types. The generic HTTP 400 and older local rejections lack enough detail to determine their cause. The journal does not establish which individual source-specific dimension caused each applicability failure. The original prompt, rubric, and validation gates were preserved. [Rejection counts and rates](evaluator_rejection_summary.csv)

The {phase2}/75 scored Phase 2 responses have a primary mean of {fmt(phase2_summary["mean"])} and median of {fmt(phase2_summary["median"])} on the 1–5 scale. These describe the scored Phase 2 subset. [Phase 3 paired comparison](COMPARATIVE_QUALITY_EVALUATION_REPORT.md)

Judge request timing is in the separate execution journal. [Groq free limits and caveats](https://console.groq.com/docs/rate-limits) · [Phase 2 scores](phase2_ai_quality_scores.csv) · [Phase 3 scores](phase3_ai_quality_scores.csv) · [Raw accepted ratings](ai_evaluation_results.jsonl) · [Request journal](ai_evaluation_execution_log.jsonl) · [Unscored response inventory](unscored_responses.csv) · [Manifest](evaluator_manifest.json)
""")
    arms = [a for a in arm_summaries if a["phase"] == "phase3"]
    stats = load_csv(OUT / "comparative_statistical_analysis.csv")
    triads = progress["matched_primary_triads"]
    invalid_by_arm = {r["configuration"]: r["rejected_attempts"] for r in rejection_rows if r["phase"] == "phase3"}
    rows = "\n".join(f"| {a['configuration']} | {a['n']}/47 | {invalid_by_arm[a['configuration']]} | "
                     f"{fmt(a['mean'])} | {fmt(a['median'])} | {fmt(a['sd'])} | "
                     f"{fmt(a['critical_rate'])} | {fmt(a['unsupported_claim_rate'])} ({a['unsupported_claims']}/{a['assessed_claims']}) | "
                     f"{a['first_successes']}/47 | {a['final_successes']}/47 | {fmt(a['p50_s'])} / {fmt(a['p95_s'])} |"
                     for a in arms)
    tests = "\n".join(f"| {r['comparison']} | {r['n']} | {r['missing_n']} | {fmt(r['mean_difference'])} | "
                      f"{fmt(r['ci_low'])} to {fmt(r['ci_high'])} | {fmt(r['rank_biserial'])} | {fmt(r['p'], 4)} | {fmt(r['holm_p'], 4)} |"
                      for r in stats)
    quality_chart = "[Paired quality figure](figures/phase3_paired_quality.pdf)" if (OUT / "figures/phase3_paired_quality.pdf").exists() else "Paired quality chart pending complete triads."
    operational_chart = "[Operational figure](figures/phase3_operational.pdf)" if (OUT / "figures/phase3_operational.pdf").exists() else "Operational PDF pending plotting dependencies."
    coverage_chart = "[Score coverage by arm](figures/phase3_score_coverage.pdf)" if (OUT / "figures/phase3_score_coverage.pdf").exists() else "Score coverage is available in the arm table."
    write("COMPARATIVE_QUALITY_EVALUATION_REPORT.md", f"""
# Comparative answer-quality evaluation

The experiment has 47 questions, each answered by A (LLM only), B (LLM + RAG) and C (full AdvisorService). There are **{triads}/47 complete AI-scored triads**. Marginal means describe the scored subset of each arm. Paired effects use only shared scored question IDs. Phase 2 observations were kept separate.

| Arm | Scored | Rejected judge attempts | Mean | Median | SD | Critical gate failure proportion | Unsupported claim proportion | First completion | Final completion | p50 / p95 (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
{rows}

The primary measure averages correctness, relevance, completeness and usefulness. The dimension table includes career and curriculum alignment, personalization, safety, groundedness and citation. Unscored and nonapplicable counts are separate. Groundedness and citation metrics are secondary. The unsupported claim rate divides unsupported claims by claims the judge could assess. Rejected attempts count invalid judge outputs, including provider JSON validation errors, so one response can contribute multiple rejections.

| Test contrast | Valid questions | Missing | Mean difference | Bootstrap 95% interval | Rank-biserial | p | Holm p |
|---|---:|---:|---:|---:|---:|---:|---:|
{tests}

Each contrast subtracts the second named arm from the first, so a positive C-B favors C on the scored pairs. The Friedman result uses complete triads and is withheld below ten. The script computes exact pairwise Wilcoxon tests with midranks and Holm correction across the primary contrasts. The question-level bootstrap uses 10,000 draws. With few pairs or all tied scores, the interval may be narrow even when substantial uncertainty remains. Incomplete pairs and triads may be nonrepresentative. An estimate from the available subset cannot determine whether C improves full-cohort answer quality. Genuine review is pending.

The original operational run completed 139/141 first attempts and recovered both failures on retry, for 141/141 final completions. The latency column uses first attempts. The CSVs also record selected-attempt latency and recovery counts. B and C matched Hit@5 at 46/47 and MRR at 0.8528. Both missed the candidate source in E090. Phase 3 fixed arm order, transient infrastructure differences, a single generated answer per cell and shared development authorship limit generalization. [Accepted operational comparison](../COMPARATIVE_EVALUATION_REPORT.md)

{operational_chart} · {quality_chart}

{coverage_chart}

[Arm summary](comparative_quality_summary.csv) · [Dimension scores](comparative_dimension_scores.csv) · [Paired statistics](comparative_statistical_analysis.csv) · [Question-level table](comparative_question_level_results.csv)
""")
    state = "partial on the confirmed free tier" if missing else "complete for all archived development responses"
    write("ADVISORSERVICE_EVALUATION_COMPLETION_REPORT.md", f"""
# AdvisorService evaluation completion report

This report records the AdvisorService evaluation for RO8 of *Evaluating Industry Readiness and Skill Alignment of IT Undergraduates Across Career Clusters in AI-Integrated Development Environments*.

## Completed and verified

- Audited all 216 saved development answers, their question IDs, configuration mappings, evidence records and the frozen 55-document, 74-chunk AdvisorService. No existing response was regenerated and the original datasets, prompts, retrieval and application architecture were preserved.
- Froze IRP-AQ-1 and created the schema-validated, resumable GPT-OSS 120B judge. AI-assisted scoring is **{state}** with {len(results)}/216 valid ratings, including {new_ratings} added after the checkpoint. Rates, errors and valid counts are reported from actual logs.
- Generated paired quality tables from available cases, including {triads}/47 complete Phase 3 triads, and verified historical operational metrics. The analysis accounts for missing cells and preserves the distinction between AI ratings and authentic human review.
- Prepared a full blinded review of 216 responses and a 48-response starter sample that retains all three responses for each selected Phase 3 question.
- The source audit revalidated the 75 accepted ratings and exercised checkpoint recovery with local fixtures. The frozen judge and draft protocol used no external API requests during the audit. [Executed test results](EVALUATOR_REGRESSION_TEST_REPORT.md)

## Remaining work

- {remaining}
- Genuine answer ratings, human–AI agreement and participant usability, acceptance and educational usefulness measures remain pending.
- All 25 held-out questions remain reserved. The protocol and frozen execution path are ready for the owner’s decision after development review. The archive excludes the reserved question file.
- Isolated whole-platform browser journeys remain pending. The Docker engine was reachable, with no platform containers running at audit time.

[Artifact inventory](ARTIFACT_INDEX.md) · [Audit](EVALUATION_STATUS_AUDIT.md) · [Rubric](ANSWER_QUALITY_RUBRIC.md) · [AI quality report](AI_QUALITY_EVALUATION_REPORT.md) · [Comparative results](COMPARATIVE_QUALITY_EVALUATION_REPORT.md) · [Human–AI agreement](HUMAN_AI_AGREEMENT_REPORT.md) · [Held-out protocol](HELD_OUT_EVALUATION_PROTOCOL.md) · [Platform evaluation plan](IRP_PLATFORM_EVALUATION_PLAN.md) · [Reproducibility](REPRODUCIBILITY.md)

[Source audit](SOURCE_CODE_AUDIT_REPORT.md) · [Applicability root cause](EVALUATOR_APPLICABILITY_ROOT_CAUSE.md) · [Draft protocol](EVALUATOR_CORRECTION_PROPOSAL.md) · [Change log](EVALUATOR_IMPLEMENTATION_CHANGELOG.md) · [Resumption plan](EVALUATION_RESUMPTION_PLAN.md) · [Costs and providers](EVALUATION_COST_AND_PROVIDER_OPTIONS.md)
""")


def package():
    reviewer = OUT / "reviewer"
    inputs = [reviewer / name for name in ("human_review_full.csv", "human_review_subset.csv",
              "review_evidence.json", "subset_evidence.json", "HUMAN_REVIEW_GUIDE.md")]
    template_columns = {"review_id", "case_id", "question", "answer", "evidence_key"}
    for file in (p for p in inputs if p.suffix == ".csv"):
        if any(value.strip() for row in load_csv(file) for key, value in row.items() if key not in template_columns):
            raise ValueError("reviewer archive requires blank reviewer copies")
    blinded_inputs = sorted([*inputs, OUT / "ANSWER_QUALITY_RUBRIC.md"])
    blinded_path = OUT / "BLINDED_HUMAN_REVIEW.zip"
    if blinded_path.exists():
        with ZipFile(blinded_path) as archive:
            if set(archive.namelist()) != {p.name for p in blinded_inputs} or any(
                archive.read(p.name) != p.read_bytes() for p in blinded_inputs
            ):
                raise ValueError("existing blinded archive differs from the preserved reviewer files")
    else:
        with ZipFile(blinded_path, "w", ZIP_DEFLATED) as archive:
            for p in blinded_inputs:
                archive.write(p, p.name)

    def version(name):
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            return None

    accepted = load(EVAL / "handover/FREEZE.json")
    write_json(OUT / "reproducibility_manifest.json", {
        "user_timezone": "Asia/Colombo", "seed": SEED, "python": platform.python_version(),
        "dependencies": {name: version(name) for name in ("httpx", "pydantic", "pytest", "matplotlib", "numpy")},
        "lock_sha256": digest(SERVICE / "uv.lock"), "runtime_freeze_sha256": digest(EVAL / "handover/FREEZE.json"),
        "raw_prior_hashes": accepted["raw_evaluation_hashes"], "corpus_fingerprint": accepted["corpus"]["content_hash"],
        "held_out": "reserved", "evaluator_manifest_sha256": digest(OUT / "evaluator_manifest.json"),
        "resume_checkpoint_sha256": digest(OUT / "resume_checkpoint.json"),
        "audit_checkpoint_sha256": digest(OUT / "audit_checkpoint.json"),
        "evaluator_request_options": {"reasoning_effort": "low", "response_format": "json_object"},
        "phase4_journal_hashes": {name: digest(OUT / name) for name in
                                 ("ai_evaluation_results.jsonl", "ai_evaluation_execution_log.jsonl")},
        "analysis_source_hashes": {p.name: digest(p) for p in sorted(OUT.glob("*.py"))},
    })
    destination = OUT / "ADVISORSERVICE_EVALUATION_HANDOVER.zip"
    generated = ("ADVISORSERVICE_EVALUATION_COMPLETION_REPORT.md", "AI_QUALITY_EVALUATION_REPORT.md",
                 "COMPARATIVE_QUALITY_EVALUATION_REPORT.md", "EVALUATION_STATUS_AUDIT.md", "ANSWER_QUALITY_RUBRIC.md",
                 "HUMAN_AI_AGREEMENT_REPORT.md", "HELD_OUT_EVALUATION_PROTOCOL.md", "IRP_PLATFORM_EVALUATION_PLAN.md",
                 "SOURCE_CODE_AUDIT_REPORT.md", "EVALUATOR_APPLICABILITY_ROOT_CAUSE.md",
                 "EVALUATOR_CORRECTION_PROPOSAL.md", "EVALUATOR_IMPLEMENTATION_CHANGELOG.md",
                 "EVALUATOR_REGRESSION_TEST_REPORT.md", "EVALUATION_RESUMPTION_PLAN.md",
                 "EVALUATION_COST_AND_PROVIDER_OPTIONS.md",
                 "REPRODUCIBILITY.md", "RATING_SCHEMA.json", "audit.json", "analysis_status.json",
                 "evaluator_manifest.json", "reproducibility_manifest.json", "human_ai_agreement.json",
                 "human_review_mapping.json", "phase2_ai_quality_scores.csv", "phase3_ai_quality_scores.csv",
                 "resume_checkpoint.json", "audit_checkpoint.json", "evaluator_rejection_summary.csv", "unscored_responses.csv",
                 "comparative_quality_summary.csv", "comparative_dimension_scores.csv",
                 "comparative_statistical_analysis.csv", "comparative_question_level_results.csv",
                 "ai_evaluation_results.jsonl", "ai_evaluation_execution_log.jsonl", "BLINDED_HUMAN_REVIEW.zip",
                 "quality_data.py", "quality_judge.py", "quality_analysis.py", "quality_report.py",
                 "quality_recovery.py", "quality_applicability_v2.py", ".gitignore",
                 "test_quality_evaluation.py", "test_quality_recovery.py")
    figures = [OUT / "figures" / f"phase3_{name}.{suffix}"
               for name in ("operational", "score_coverage", "paired_quality") for suffix in ("pdf", "png")]
    covered = [*inputs, *(OUT / name for name in generated), *(p for p in figures if p.is_file())]
    inventory = "# Phase 4 artifact inventory\n\nAll paths below are relative to AdvisorService.\n\n"
    inventory += "\n".join(f"- [{p.relative_to(SERVICE).as_posix()}]({p.relative_to(OUT).as_posix()})" for p in sorted(covered))
    inventory += "\n- [evaluation/phase4/ADVISORSERVICE_EVALUATION_HANDOVER.zip](ADVISORSERVICE_EVALUATION_HANDOVER.zip)\n"
    write("ARTIFACT_INDEX.md", inventory)
    raw = [SERVICE / name for name in accepted["raw_evaluation_hashes"]]
    supporting = [EVAL / name for name in ("INTEGRATION_REPORT.md", "COMPARATIVE_EVALUATION_REPORT.md", "handover_analysis.py",
                  "evaluation_rubric.md", "research_validation_protocol.md", "handover/FREEZE.json",
                  "handover/RAW_RUNS.md", "handover/FINAL_EVALUATION_REPORT.md", "handover/FINAL_TECHNICAL_REPORT.md",
                  "handover/REPRODUCIBILITY.md")]
    staging = destination.with_suffix(".zip.tmp")
    with ZipFile(staging, "w", ZIP_DEFLATED) as archive:
        for p in sorted(set(covered + raw + supporting + [SERVICE / "README.md", OUT / "ARTIFACT_INDEX.md"])):
            archive.write(p, p.relative_to(SERVICE).as_posix())
    staging.replace(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend-build-status", required=True)
    args = parser.parse_args()
    with evaluation_lock(OUT):
        report(args.frontend_build_status)
        package()
