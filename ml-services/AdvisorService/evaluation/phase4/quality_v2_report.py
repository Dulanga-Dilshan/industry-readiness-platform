"""Publish V2 artifacts without writing to the V1 results tree."""
from __future__ import annotations

from collections import Counter
from importlib.metadata import PackageNotFoundError, version
from platform import python_version
from zipfile import ZIP_DEFLATED, ZipFile

from quality_data import OUT, SERVICE, csv_file, digest, load, load_csv, write_json
from quality_report import fmt, rejection_rate_label, rejection_summary


def publish(output, rows, results, events, pilot):
    def write(name, content):
        (output / name).write_text(content.strip() + "\n", encoding="utf-8")

    status = load(output / "analysis_status.json")
    manifest = load(output / "evaluator_manifest.json")
    total = len(rows)
    accepted = len(results)
    starts = Counter(e["review_id"] for e in events if e["event"] == "request_started")
    accepted_ids = {r["review_id"] for r in results}
    outcomes = Counter(e["outcome"] for e in events if e["event"] == "request_finished")
    tokens = sum((r.get("usage") or {}).get("total_tokens", 0) for r in results)
    provider_fingerprints = sorted({r["model_revision"] for r in results if r.get("model_revision")})
    by_arm = rejection_summary(events, {i: {"phase": r["phase"], "configuration": r["raw"]["arm"]} for i, r in rows.items()})
    csv_file(output / "evaluator_rejection_summary.csv", by_arm, list(by_arm[0]))
    remaining = [{"review_id": i, "phase": row["phase"], "case_id": row["case"]["id"],
                  "configuration": row["raw"]["arm"], "attempts": starts[i],
                  "status": "exhausted" if starts[i] >= manifest["max_requests_per_review"] else "eligible"}
                 for i, row in sorted(rows.items()) if i not in accepted_ids]
    csv_file(output / "unscored_responses.csv", remaining,
             ["review_id", "phase", "case_id", "configuration", "attempts", "status"])

    def rejection_lines(arms):
        return "\n".join(
            f"| {r['phase']} | {r['configuration']} | {r['scored_attempts']} | {rejection_rate_label(r)} | "
            f"{r['source_applicability']} | {r['rate_limited']} |" for r in arms)

    columns = """| Phase | Arm | Accepted | Rejected judge returns | Source-rule rejections | Rate limits |
|---|---|---:|---:|---:|---:|"""
    unmet = "failed" if pilot["decision"] == "fail" else "pending"
    checks = "\n".join(f"- {key.replace('_', ' ')} — {'met' if ok else unmet}"
                       for key, ok in pilot["checks"].items())
    diagnostics_file = output / "pilot_rejection_diagnostics.json"
    diagnostic_note = ""
    if diagnostics_file.exists():
        diagnostic_note = (
            "Local replay of the eight rejected Configuration A outputs identified five unrecognized issue "
            "types, one unexpected JSON field and two nonverbatim excerpts. The two exhausted reviews include "
            "the unresolved marker sentinel. No applicability rejection was observed, but coverage was "
            "differential because the eight rejected returns all came from A.\n\n"
            "An independently versioned follow-up could encode the existing issue types as a JSON enum "
            "and constrain the allowed response keys. It should preserve the independent support check and "
            "verbatim excerpt validator. Freeze that protocol and validate it separately before official "
            "scoring. No additional pilot is authorized by the recorded V2 result. "
            "[Rejection diagnostics](pilot_rejection_diagnostics.json)"
        )
    def percent(value):
        return f"{value:.1%}" if value is not None else "—"

    write("V2_PILOT_VALIDATION_REPORT.md", f"""
# V2 pilot validation

**Decision: {pilot['decision']}.** {pilot['valid_ratings']}/36 accepted ratings and {pilot['reviews_with_attempts']}/36 reviews attempted. The last pilot outcome was `{pilot['last_pilot_outcome'] or 'none'}`.

{columns}
{rejection_lines(pilot['arm_results'])}

Schema compliance was {percent(pilot['shape_compliance'])}. Source compliance was {percent(pilot['source_compliance'])} on {pilot['source_returns']} assessable returns. The unresolved-marker sentinel {'had a valid flag' if pilot['unresolved_markers_flagged'] else 'had no accepted flag'}. The accepted ratings recorded {pilot['critical_gate_failures']} critical-gate failures. This pilot does not establish sensitivity for critical errors outside the sentinel.

{checks}

{diagnostic_note}

[Frozen protocol](V2_PILOT_PROTOCOL.md) · [Machine-readable decision](pilot_validation.json)
""")
    write("V1_V2_COMPARABILITY_REPORT.md", f"""
# V1 and V2 comparability

The V1 checkpoint contains 75 accepted ratings and 117 requests. V2 uses the same model family, rubric and formulas, with an explicit source-applicability mask and a different frozen prompt. Judge scores from the two protocols remain in separate journals and analyses.

The pilot has {pilot['v1_matches']} shared accepted V1/V2 ratings, with {percent(pilot['within_one'])} within one point. Its signed median change in the primary composite is {fmt(pilot['median_shift'])} on the 1–5 scale. Shared accepted observations are subject to selection effects and do not establish equivalence. A favorable change in quality scores is not a pilot criterion.
""")
    write("V2_AI_QUALITY_EVALUATION_REPORT.md", f"""
# V2 AI-assisted evaluation

V2 contains **{accepted}/{total}** accepted ratings. Phase 2 coverage is {status['phase2_scores']}/75 and Phase 3 coverage is {status['phase3_scores']}/141. There are {total-accepted} unscored responses and {sum(r['status']=='exhausted' for r in remaining)} are exhausted. The pilot decision is **{pilot['decision']}**.

{columns}
{rejection_lines(by_arm)}

First attempts account for {sum(r['attempt']==1 for r in results)} accepted ratings and retries account for {sum(r['attempt']>1 for r in results)}. The journal records {sum(starts.values())} requests and the following outcomes: {', '.join(f'{key}={value}' for key,value in sorted(outcomes.items())) or 'none'}. Groq quota and transport failures are tracked separately from judge returns. No missing rating was imputed.

The served model was pinned to `{manifest['model']}`. Accepted responses reported {tokens:,} tokens and {len(provider_fingerprints)} distinct serving fingerprints. Rejected-request token use is unavailable.

[Rejection data](evaluator_rejection_summary.csv) · [Pending ratings](unscored_responses.csv) · [Journal](ai_evaluation_execution_log.jsonl)
""")
    stats = load_csv(output / "comparative_statistical_analysis.csv")
    table = "\n".join(f"| {r['comparison']} | {r['n']} | {r['missing_n']} | {fmt(r['mean_difference'])} | "
                      f"{fmt(r['ci_low'])} to {fmt(r['ci_high'])} | {fmt(r['rank_biserial'])} | "
                      f"{fmt(r['p'],4)} | {fmt(r['holm_p'],4)} |" for r in stats)
    write("V2_COMPARATIVE_QUALITY_EVALUATION_REPORT.md", f"""
# V2 comparative quality evaluation

There are **{status['matched_primary_triads']}/47 complete comparative triads**. These statistics use only V2 ratings on the preserved Phase 3 answers. When coverage is partial, figures and comparisons describe the available cases. The purposive pilot and configuration-specific missingness limit generalization. Small p-values in these selected cases cannot support a cohort-level claim about A, B, or C.

| Comparison | Valid questions | Missing | Difference | Bootstrap 95% interval | Rank-biserial | p | Holm p |
|---|---:|---:|---:|---:|---:|---:|---:|
{table}

Friedman requires ten complete triads under the predefined methodology. The comparison CSVs also record dimensions, critical-error rates, assessed unsupported claims, coverage and missingness. The sign of each paired difference follows the comparison header.

[Arm summary](comparative_quality_summary.csv) · [Dimensions](comparative_dimension_scores.csv) · [Paired results](comparative_question_level_results.csv) · [Statistics](comparative_statistical_analysis.csv)
""")
    write("ADVISORSERVICE_EVALUATION_COMPLETION_REPORT.md", f"""
# AdvisorService V2 evaluation completion report

The IRP-AQ-judge-2 protocol evaluates the 216 preserved answers in a separate V2 stream. Pilot decision is **{pilot['decision']}**. V2 has **{accepted}/216** ratings and {status['matched_primary_triads']}/47 complete Phase 3 triads. All 75 V1 ratings and 117 V1 attempts remain in the V1 handover.

The blinded human-review package remains in V1. Use `quality_v2.py report --human <review CSV>` for V2 agreement when genuine reviews are available. All 25 held-out questions remain reserved.

[Pilot](V2_PILOT_VALIDATION_REPORT.md) · [Comparability](V1_V2_COMPARABILITY_REPORT.md) · [AI quality](V2_AI_QUALITY_EVALUATION_REPORT.md) · [Comparison](V2_COMPARATIVE_QUALITY_EVALUATION_REPORT.md) · [Local tests](V2_REGRESSION_TEST_REPORT.md)
""")
    files = ("evaluator_manifest.json", "pilot_plan.json", "pilot_validation.json", "RATING_SCHEMA.json",
             "ai_evaluation_results.jsonl", "ai_evaluation_execution_log.jsonl")
    if diagnostics_file.exists():
        files += (diagnostics_file.name,)
    v1_archive = OUT / "ADVISORSERVICE_EVALUATION_HANDOVER.zip"
    source_names = ("quality_v2.py", "quality_v2_report.py", "quality_judge.py", "quality_analysis.py",
                    "quality_recovery.py", "quality_data.py", "quality_report.py", "test_quality_v2.py", ".gitignore")
    dependencies = {}
    for name in ("httpx", "pydantic", "matplotlib", "numpy", "pytest"):
        try:
            dependencies[name] = version(name)
        except PackageNotFoundError:
            dependencies[name] = None
    write_json(output / "reproducibility_manifest.json",
               {"stage": "development", "held_out": "reserved", "seed": manifest["seed"],
                "python": python_version(), "dependencies": dependencies,
                "provider_serving_fingerprints": provider_fingerprints,
                "v2_sha256": {name: digest(output / name) for name in files},
                "source_sha256": {name: digest(OUT / name) for name in source_names},
                "v1_archive_sha256": digest(v1_archive)})
    destination = output / "ADVISORSERVICE_EVALUATION_HANDOVER.zip"
    exported = [p for p in output.iterdir() if p.is_file() and p.suffix in {".md", ".csv", ".json", ".jsonl"}]
    figures = output / "figures"
    if figures.exists():
        exported.extend(p for p in figures.iterdir() if p.is_file() and p.suffix in {".png", ".pdf"})
    index = output / "ARTIFACT_INDEX.md"
    if index not in exported:
        exported.append(index)
    write(index.name, "# V2 evaluation artifacts\n\n" + "\n".join(
        f"- [{p.relative_to(output).as_posix()}]({p.relative_to(output).as_posix()})" for p in sorted(exported))
        + "\n- [Handover archive](ADVISORSERVICE_EVALUATION_HANDOVER.zip)")
    staging = destination.with_suffix(".zip.tmp")
    with ZipFile(staging, "w", ZIP_DEFLATED) as archive:
        archive.write(v1_archive, "history/V1_ADVISORSERVICE_EVALUATION_HANDOVER.zip")
        for p in sorted(exported + [OUT / name for name in source_names] + [OUT / "ANSWER_QUALITY_RUBRIC.md"]):
            archive.write(p, p.relative_to(SERVICE).as_posix())
    staging.replace(destination)
