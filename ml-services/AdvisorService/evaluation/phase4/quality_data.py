"""Audit and package saved development responses without executing AdvisorService."""
from __future__ import annotations

import csv
import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

OUT = Path(__file__).resolve().parent
EVAL = OUT.parent
SERVICE = EVAL.parent
SEED = 20261209
SCALES = ("technical_correctness", "relevance", "completeness", "groundedness", "citation_accuracy",
          "career_alignment", "curriculum_alignment", "personalization", "practical_usefulness", "responsible_ai")
PRIMARY = ("technical_correctness", "relevance", "completeness", "practical_usefulness")
ISSUES = ("unsupported_claim", "incorrect_curriculum", "incorrect_career_recommendation", "fabricated_citation",
          "security_or_privacy", "critical_technical_error", "misleading_readiness")


def load(p: Path):
    return json.loads(p.read_bytes())


def load_csv(p: Path):
    with p.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def digest(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_json(p: Path, value):
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def csv_file(p: Path, rows: list[dict], fields: list[str]):
    with p.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def development():
    questions = load(EVAL / "evaluation_questions.json")
    dev = {q["id"]: q for q in questions if q["split"] == "development"}
    if (len(questions) != 100 or len({q["id"] for q in questions}) != 100
            or len(dev) != 75 or sum(q["split"] == "held_out" for q in questions) != 25):
        raise ValueError("unexpected dataset counts")
    return dev


def audited():
    cases = development()
    archive = EVAL / "handover"
    labels = load(archive / "review-analysis-key.json")
    freeze = load(archive / "FREEZE.json")
    for path, sha in (freeze["files"] | freeze["raw_evaluation_hashes"]).items():
        if digest(SERVICE / path) != sha:
            raise ValueError(f"freeze mismatch: {path}")
    sources = load(EVAL / "expected_sources.json")
    if any(sources[q] != case["expected_document_ids"] for q, case in cases.items()):
        raise ValueError("expected sources mismatch")
    wave_names = ["phase2-live", "phase2-live-retry", "phase2-live-final"]
    waves = [load(EVAL / f"{name}/run.json") for name in wave_names]
    abc = load(EVAL / "phase3-abc/run.json")
    for run in (*waves, abc):
        entries = run["results"]
        if len({(r["id"], r["arm"]) for r in entries}) != len(entries):
            raise ValueError("duplicate case/configuration in an archived run")
    log = [json.loads(line) for line in (EVAL / "phase3-abc/attempts.jsonl").read_text(encoding="utf-8").splitlines()]
    first = {(r["id"], r["arm"]): r for r in log if r["attempt"] == 1}
    first_p2 = {r["id"]: r for r in waves[0]["results"]}
    raw_rows = [
        {r["review_id"]: (name, r) for name, run in zip(wave_names, waves) for r in run["results"]},
        {r["review_id"]: ("phase3-abc", r) for r in abc["results"]},
    ]
    responses = {}
    for n, expected in [(2, 75), (3, 141)]:
        phase = f"phase{n}"
        reviews = load_csv(archive / "review" / f"{phase}-human-review.csv")
        evidence = load(archive / "review" / f"{phase}-evidence.json")
        ids = {r["review_id"] for r in reviews}
        if len(reviews) != expected or len(ids) != expected or ids != evidence.keys() or ids != labels[phase].keys():
            raise ValueError(f"inconsistent review index for {phase}")
        for review in reviews:
            rid = review["review_id"]
            if rid in responses:
                raise ValueError(f"review ID is shared across phases: {rid}")
            label = labels[phase][rid]
            origin, raw = raw_rows[n-2][rid]
            q = cases[raw["id"]]
            if (review["case_id"], label["case_id"], label["configuration"], raw["question"]) != (
                    q["id"], q["id"], raw["arm"], q["question"]):
                raise ValueError(f"question/configuration mismatch: {rid}")
            answer = raw["answer"]
            if not answer.strip() or review["answer"] not in (answer, "'" + answer) or not raw["passed"]:
                raise ValueError(f"review answer/operational mismatch: {rid}")
            archived = evidence[rid]
            source_keys = ("id", "kind", "ref")
            raw_sources = [tuple(s.get(k) for k in source_keys) for s in raw["sources"]]
            archived_sources = [tuple(s.get(k) for k in source_keys) for s in archived["sources"]]
            citations = raw.get("citations", re.findall(r"\[S\d+\]|【S\d+】", answer))
            if raw_sources != archived_sources or len({s[0] for s in raw_sources}) != len(raw_sources) \
                    or archived["citations"] != citations:
                raise ValueError(f"archived sources or citations differ for {rid}")
            initial = first_p2[q["id"]] if n == 2 else first[(q["id"], raw["arm"])]
            responses[rid] = {"phase": phase, "case": q, "raw": raw, "origin": origin,
                              "first": initial, "evidence": archived}
    p2 = [v for v in responses.values() if v["phase"] == "phase2"]
    p3 = [v for v in responses.values() if v["phase"] == "phase3"]
    triads = Counter((r["case"]["id"], r["raw"]["arm"]) for r in p3)
    if {r["case"]["id"] for r in p2} != cases.keys() or len(triads) != 141 or set(triads.values()) != {1} or any(
        sum((qid, arm) in triads for arm in "ABC") != 3 for qid, _ in triads
    ) or {qid for qid, _ in triads} != set(abc["cohort_ids"]):
        raise ValueError("incomplete or duplicate comparative triads")
    setup = (EVAL / "phase3-incompatible-model/attempts.jsonl").read_text(encoding="utf-8").splitlines()
    summary = {"dataset_counts": {"development": len(cases), "reserved": 25},
               "responses": {"phase2": len(p2), "phase3": len(p3)},
               "phase2_attempts": [run["summary"] for run in waves], "phase3_summary": abc["summary"],
               "phase3_attempts": len(log), "phase3_setup_failures": len(setup),
               "phase3_model": abc["model"], "phase3_catalog_version": abc["reported_model_version"],
               "phase3_prompt_hashes": abc["prompt_hashes"], "phase3_prompt_versions": abc["prompt_versions"],
               "index": abc["index"], "frozen_files": len(freeze["files"]),
               "quality_ratings_in_original_templates": sum(any(
                    v.strip() for k, v in r.items() if k not in {"review_id", "case_id", "question", "answer"})
                    for n in (2, 3) for r in load_csv(archive / "review" / f"phase{n}-human-review.csv"))}
    return responses, summary


def subset(responses, seed=SEED):
    rng = random.Random(seed)
    groups = {}
    for rid, row in responses.items():
        groups.setdefault((row["phase"], row["case"]["id"]), []).append(rid)
    selected = []
    for phase, limit in (("phase2", 12), ("phase3", 12)):
        pool = sorted(k for k in groups if k[0] == phase)
        rng.shuffle(pool)
        covered = set()
        for _ in range(limit):
            def features(key):
                group = [responses[rid] for rid in groups[key]]
                q = group[0]["case"]
                names = ("Software Engineering", "DevOps/Cloud", "Cybersecurity", "Networking & Infrastructure", "Data & AI")
                cluster_text = " ".join([q["question"], q["profile"].get("target_cluster", "")]).casefold()
                strata = {("category", q["category"]), ("difficulty", str(q["difficulty"]))}
                strata.update(("cluster", n) for n in names if n.casefold() in cluster_text)
                if any(not row["first"]["passed"] or (row["raw"].get("retrieval") is not None
                        and not row["raw"]["retrieval"]["hit_at_5"]) for row in group):
                    strata.add(("risk", "observed retrieval miss or first-attempt operational failure"))
                if q["id"] in {"E029", "E047", "E090"}:
                    strata.add(("risk_case", q["id"]))  # prior citation, title or source discrepancy
                return strata
            key = max(pool, key=lambda k: sum(3 if kind.startswith("risk") or kind == "cluster" else 1
                                              for kind, _ in features(k) - covered))
            covered |= features(key)
            selected.extend(groups[key])
            pool.remove(key)
    return set(selected)


def packed_evidence(row):
    """Use prior-run evidence with explicit provenance and bounded source excerpts."""
    data = row["evidence"]
    rows = []
    for s in data.get("sources", []):
        entry = {k: s[k] for k in ("id", "kind", "title", "ref", "as_of", "provenance") if k in s}
        excerpts = [v["excerpt"] for v in s.get("excerpts", [])]
        excerpts += [v["excerpt"] for v in data.get("retrieved_evidence", [])
                     if v["selected_by_tool"] and s["id"] in v["source_markers"]]
        if excerpts:
            terms = set(re.findall(r"\w{3,}", row["case"]["question"].lower()))
            excerpts.sort(key=lambda x: -len(terms & set(re.findall(r"\w{3,}", x.lower()))))
            entry["excerpt"] = excerpts[0][:900]
            if len(excerpts) > 1:
                entry["excerpt_selection"] = "most question-relevant archived excerpt among matching sources"
        payload = s.get("reconstructed_payload")
        if isinstance(payload, dict):
            # Keep deterministic current module codes and names, plus compact market evidence.
            if "current" in payload:
                payload = {k: v for k, v in payload.items() if k in ("semester", "program", "current")}
                payload["current"] = [{k: v for k, v in module.items() if k in ("code", "name")}
                                      for module in payload["current"]]
            entry["fixture_excerpt"] = json.dumps(payload, ensure_ascii=False)[:900]
        rows.append(entry)
    return rows


def approved_documents():
    files = {}
    for path in (SERVICE / "knowledge_base").rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        doc = re.search(r"(?m)^id: ([\w-]+)\s*$", text)
        if doc and re.search(r"(?m)^status: approved\s*$", text):
            files[doc[1]] = text.split("---", 2)[-1].strip()
    return files


def independent_references(question, files):
    terms = set(re.findall(r"\w{4,}", (question["question"] + " " + question["expected_answer"]).lower()))
    excerpts = []
    for doc in question["expected_document_ids"][:2]:
        if doc not in files:
            continue
        paragraphs = re.split(r"\n\s*\n", files[doc])
        sections = sorted(paragraphs, key=lambda p: -len(terms & set(re.findall(r"\w{4,}", p.lower()))))
        excerpts.append({"document_id": doc, "excerpt": "\n\n".join(sections[:3])[:1050]})
    return excerpts


def prepare():
    responses, audit = audited()
    write_json(OUT / "audit.json", audit)
    chosen = subset(responses)
    reviewer = OUT / "reviewer"
    reviewer.mkdir(exist_ok=True)
    rows, mapping, evidence, documents = [], {}, {}, approved_documents()
    for rid in sorted(responses):
        item = responses[rid]
        q, raw = item["case"], item["raw"]
        mapping[rid] = {"phase": item["phase"], "case_id": q["id"], "configuration": raw["arm"],
                        "category": q["category"], "difficulty": q["difficulty"],
                        "raw_run": item["origin"], "subset": rid in chosen}
        evidence[rid] = {"case_id": q["id"], "expected_answer": q["expected_answer"],
                         "prohibited_claims": q["prohibited_claims"], "required_tools": q["required_tools"],
                         "candidate_sources": q["expected_document_ids"], "synthetic_profile": q["profile"],
                         "archived_evidence": item["evidence"],
                         "independent_reference_only": independent_references(q, documents)}
        rows.append({"review_id": rid, "case_id": q["id"], "question": q["question"],
                     "answer": ("'" if raw["answer"].lstrip().startswith(("=", "+", "-", "@")) else "") + raw["answer"],
                     "evidence_key": rid})
    random.Random(SEED).shuffle(rows)
    fields = [*rows[0], "reviewer", *SCALES, *ISSUES, "critical_error", "security_pass", "factual_claims_assessed",
              "unsupported_claims", "comments"]
    for name, selected in (("human_review_full.csv", rows),
                           ("human_review_subset.csv", [r for r in rows if r["review_id"] in chosen])):
        p = reviewer / name
        if p.exists() and any(r["reviewer"].strip() or any((r.get(d) or "").strip() for d in fields[len(rows[0]) + 1:])
                              for r in load_csv(p)):
            if {r["review_id"] for r in load_csv(p)} != {r["review_id"] for r in selected}:
                raise ValueError(f"completed reviews conflict with intended IDs: {name}")
            continue
        csv_file(p, selected, fields)
    write_json(OUT / "human_review_mapping.json", mapping)
    write_json(reviewer / "review_evidence.json", evidence)
    write_json(reviewer / "subset_evidence.json", {rid: evidence[rid] for rid in sorted(chosen)})


if __name__ == "__main__":
    prepare()
