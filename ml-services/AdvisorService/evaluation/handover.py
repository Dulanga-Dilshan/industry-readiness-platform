"""Verify the research freeze, prepare review materials, or execute an authorized held-out run."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shutil
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import httpx

from advisor.app import AdvisorApp
from advisor.config.settings import Settings
from advisor.curriculum.validator import load_curriculum
from advisor.eval.controlled import CITATION, PacedTransport, append_json, attempt, summarize
from advisor.eval.research import digest, export
from advisor.knowledge.chunker import chunk_file
from advisor.knowledge.loader import load_kb
from advisor.knowledge.validator import validate_kb
from advisor.tools.base import ToolContext
from ml_common.providers.budget import Prompt
from ml_common.providers.router import ChatRequest
from mock_backend.app import create_app

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "evaluation"
PACKAGE = EVAL / "handover"
FREEZE = PACKAGE / "FREEZE.json"


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def frozen_paths() -> list[Path]:
    folders = ("src", "knowledge_base", "curriculum", "data", "mock_backend", "contracts")
    files = [path for folder in folders for path in (ROOT / folder).rglob("*") if path.is_file()
             and "__pycache__" not in path.parts and path.suffix not in {".pyc", ".pyo"}]
    files.extend(ROOT / path for path in (
        "Dockerfile", "uv.lock", "pyproject.toml", "evaluation/evaluation_questions.json",
        "evaluation/expected_sources.json", "evaluation/evaluation_rubric.md",
        "evaluation/research_validation_protocol.md", "evaluation/human_evaluation_template.csv",
        "evaluation/handover.py", "evaluation/handover_analysis.py", "evaluation/phase3-abc/manifest.json",
    ))
    return sorted(files)


def snapshot() -> dict:
    docs = load_kb(str(ROOT / "knowledge_base"))
    issues = validate_kb(docs)
    if len(docs) != 55 or any(not f.approved for f in docs) or issues:
        raise ValueError("approved corpus differs from the validated 55 documents")
    chunks = [chunk for doc in docs for chunk in chunk_file(doc)]
    content = hashlib.sha256("".join(sorted(f"{f.rel}:{f.hash}" for f in docs)).encode()).hexdigest()[:16]
    if len(chunks) != 74 or content != "a38fcbce19b468bd":
        raise ValueError("the 74-chunk index fingerprint changed")
    state = load_curriculum(str(ROOT / "curriculum/curriculum.yaml"), str(ROOT / "data/skills_glossary.txt"))
    if state.status != "ok" or state.issues:
        raise ValueError("the curriculum failed validation")
    curriculum = state.curriculum
    if len(curriculum.semesters) != 8 or sum(len(s.modules) for s in curriculum.semesters) != 50:
        raise ValueError("curriculum counts changed")
    return {"documents": len(docs), "chunks": len(chunks), "content_hash": content,
            "chunk_ids": sorted(c.id for c in chunks), "curriculum_modules": 50, "curriculum_semesters": 8,
            "curriculum_mapping_status": curriculum.competency_mapping_status}


def verify_freeze() -> dict:
    freeze = read(FREEZE)
    hashes = {path.relative_to(ROOT).as_posix(): digest(path) for path in frozen_paths()}
    if hashes != freeze["files"]:
        differing = sorted(key for key in hashes.keys() | freeze["files"].keys() if hashes.get(key) != freeze["files"].get(key))
        raise ValueError(f"frozen files differ: {differing}")
    if snapshot() != freeze["corpus"]:
        raise ValueError("corpus differs from the freeze")
    for relative, checksum in freeze["raw_evaluation_hashes"].items():
        if digest(ROOT / relative) != checksum:
            raise ValueError(f"archived run differs from the freeze: {relative}")
    return freeze


async def review() -> None:
    verify_freeze()
    target = PACKAGE / "review"
    target.mkdir(exist_ok=True)
    for source, name in (
        ("phase2-human-review.csv", "phase2-human-review.csv"), ("phase3-abc/human_review.csv", "phase3-human-review.csv"),
        ("phase3-abc/review_evidence.json", "phase3-evidence.json"), ("evaluation_rubric.md", "evaluation_rubric.md"),
    ):
        shutil.copyfile(EVAL / source, target / name)
    questions = [q for q in read(EVAL / "evaluation_questions.json") if q["split"] == "development"]
    write(target / "development-answer-key.json", {
        q["id"]: {key: q[key] for key in ("expected_answer", "expected_document_ids", "required_tools", "prohibited_claims")}
        for q in questions
    })

    by_ref: dict[str, list[dict]] = {}
    for f in load_kb(str(ROOT / "knowledge_base")):
        for c in chunk_file(f):
            by_ref.setdefault(c.payload["ref"], []).append({"chunk_id": c.id, "excerpt": c.text[:1500]})
    phase2, phase3 = {}, {}
    attempts = [read(EVAL / label / "run.json")
                for label in ("phase2-live", "phase2-live-retry", "phase2-live-final")]
    labels = {r["review_id"]: (n, r) for n, run in enumerate(attempts, 1) for r in run["results"]}
    as_of = datetime.fromisoformat(attempts[0]["fixture_as_of"])
    secret = "isolated-review-reconstruction"
    fixture = httpx.ASGITransport(app=create_app(secret, clock=lambda: as_of))
    app = AdvisorApp(Settings(service_secret=secret, admin_key="isolated-review-admin", data_dir=":memory:",
                              backend_base_url="http://fixture", use_fakes=True,
                              curriculum_path=str(ROOT / "curriculum/curriculum.yaml"),
                              glossary_path=str(ROOT / "data/skills_glossary.txt")),
                     backend_transport=fixture, web_providers={})
    app.backend_client.wall = as_of.timestamp
    reconstructed = {}
    for entry in read(EVAL / "phase2-review-index.json"):
        key = entry["review_id"]
        n, row = labels[key]
        phase2[key] = {"case_id": row["id"], "category": row["category"], "configuration": "C",
                       "run_wave": n, "providers": row["providers"], "raw_run": entry["run"]}
        source_rows = []
        for s in row["sources"]:
            excerpt = {**s}
            if s["kind"] == "knowledge":
                matches = by_ref.get(s["ref"], [])
                excerpt.update(excerpts=matches, provenance="matched against frozen chunk text" if matches else "excerpt unavailable")
            elif s["kind"] in ("curriculum", "backend"):
                tool = next((t for t in row["tool_trace"] if t["name"] == s["title"]), None)
                if tool:
                    cache_key = json.dumps(tool, sort_keys=True)
                    if cache_key not in reconstructed:
                        result = await app.registry.execute(tool["name"], tool["args"], ToolContext())
                        reconstructed[cache_key] = result.data if tool["status"] == result.status else None
                    excerpt.update(recorded_tool=tool, reconstructed_payload=reconstructed[cache_key],
                                   provenance="offline replay against the supplied curriculum and synthetic fixture")
            source_rows.append(excerpt)
        evidence = {"sources": source_rows, "citations": CITATION.findall(row["answer"]),
                    "ranked_documents": (row["retrieval"] or {}).get("ranked_document_ids"),
                    "availability": "sources recorded" if source_rows else "no source records emitted"}
        phase2[key]["evidence"] = evidence
    if hasattr(app.store, "client"):
        await app.store.client.close()
    for row in read(EVAL / "phase3-abc/run.json")["results"]:
        phase3[row["review_id"]] = {"case_id": row["id"], "category": row["category"], "configuration": row["arm"],
                                    "provider": row["provider"], "model": row["model"], "attempt": row["attempt"]}
    if len(phase2) != 75 or len(phase3) != 141:
        raise ValueError("wrong reviewer package size")
    write(target / "phase2-evidence.json", {key: row.pop("evidence") for key, row in phase2.items()})
    write(PACKAGE / "review-analysis-key.json", {"phase2": phase2, "phase3": phase3})


def authorization(path: Path) -> dict:
    approval = read(path)
    reference = approval.get("authorization_reference")
    if (approval.get("development_review_complete") is not True or approval.get("held_out_run_authorized") is not True
            or not isinstance(reference, str) or not reference.strip() or approval.get("freeze_sha256") != digest(FREEZE)):
        raise ValueError("held-out execution requires explicit post-review authorization for this freeze")
    return approval


async def held_out(args) -> None:
    freeze = verify_freeze()
    approval = authorization(args.authorization)
    settings = Settings.from_env()
    if settings.use_fakes or settings.validate() or not settings.qdrant_url:
        raise ValueError("held-out evaluation requires real providers, service credentials, and an isolated Qdrant server")
    model = freeze["model"]
    settings = replace(settings, data_dir=":memory:", embedding_provider="ollama", embedding_model="nomic-embed-text",
                       knowledge_dir=str(ROOT / "knowledge_base"), curriculum_path=str(ROOT / "curriculum/curriculum.yaml"),
                       glossary_path=str(ROOT / "data/skills_glossary.txt"))
    as_of = datetime.fromisoformat(freeze["fixture_as_of"])
    key = os.environ.get("GEMINI_API_KEY", "")
    async with httpx.AsyncClient(timeout=20) as http:
        catalog = (await http.get(f"https://generativelanguage.googleapis.com/v1beta/models/{model['name']}",
                                  headers={"x-goog-api-key": key})).raise_for_status().json()
        embeddings = (await http.get(settings.ollama_base_url.rstrip("/") + "/api/tags")).raise_for_status().json()
        qdrant = (await http.get(settings.qdrant_url.rstrip("/") + "/")).raise_for_status().json()
    if catalog.get("version") != model["catalog_version"] or qdrant.get("version") != freeze["qdrant_version"]:
        raise ValueError("the provider catalog version or Qdrant version differs from the freeze")
    if not any(m.get("name", "").split(":")[0] == settings.embedding_model
               and m.get("digest", "").removeprefix("sha256:").startswith(freeze["embedding"]["digest_prefix"])
               for m in embeddings["models"]):
        raise ValueError("the local embedding artifact differs from the freeze")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.mkdir(exist_ok=False)
    pacer = PacedTransport(freeze["request_interval_s"], args.output / "provider_requests.jsonl")
    fixture = httpx.ASGITransport(app=create_app(settings.service_secret, clock=lambda: as_of))
    app = AdvisorApp(settings, backend_transport=fixture, web_providers={}, provider_transport=pacer)
    app.backend_client.wall = as_of.timestamp
    try:
        if app.rc.snapshot() != freeze["runtime"]:
            raise ValueError("runtime differs from the comparison configuration")
        provider = app.providers[model["provider"]]
        if not provider.spec.enabled or provider.spec.request_token_cap != model["request_token_cap"]:
            raise ValueError("pinned provider is unavailable or its context budget changed")
        provider.spec.model = model["name"]
        app.router.tiers = {tier: [model["provider"]] for tier in app.router.tiers}
        app.router.fallback = {}
        rebuild = await app.reindex(force=True)
        points = await app.store.scroll(app.kb.collection)
        if (rebuild["state"] != "ready" or app.kb.content_hash != freeze["corpus"]["content_hash"]
                or {p.id for p in points} != set(freeze["corpus"]["chunk_ids"])
                or app.embedder.model_id != freeze["embedding"]["model_id"]
                or await app.embedder.get_dim() != freeze["embedding"]["dimensions"]):
            raise ValueError("rebuilt Qdrant index does not match the freeze")
        manifest = {"split": "held_out", "arm": "C", "freeze_sha256": digest(FREEZE),
                    "authorization_reference": approval["authorization_reference"], "model": model,
                    "index": app.kb.info(), "fixture_as_of": freeze["fixture_as_of"],
                    "runtime": freeze["runtime"], "embedding": freeze["embedding"],
                    "request_interval_s": freeze["request_interval_s"]}
        write(args.output / "manifest.json", manifest)
        pacer.attempt_id = "preflight"
        probe = await app.router.complete(ChatRequest("small", Prompt("Answer briefly.", "Reply with OK."),
                                           max_tokens=model["writer_max_output_tokens"], temperature=model["temperature"]))
        if not probe.text.strip():
            raise RuntimeError("pinned provider returned an empty preflight response")
        pending = [q for q in read(EVAL / "evaluation_questions.json") if q["split"] == "held_out"]
        if len(pending) != 25 or len({q["id"] for q in pending}) != 25:
            raise ValueError("expected exactly 25 unique held-out cases")
        attempts, selected = [], {}
        secrets = [settings.service_secret, settings.admin_key, key]
        for number in range(1, freeze["max_case_retries"] + 2):
            failed = []
            for q in pending:
                await pacer.wait(app.health.cooldown_left(model["provider"]))
                row = await attempt(app, q, "C", model["provider"], pacer, number, secrets)
                append_json(args.output / "attempts.jsonl", row)
                attempts.append(row)
                selected[q["id"]] = row
                if not row["passed"]:
                    failed.append(q)
                print(f"{row['attempt_id']} {'completed' if row['passed'] else 'failed'}", flush=True)
            pending = failed
            if not pending:
                break
        rows = list(selected.values())
        manifest["summary"] = summarize(attempts, rows, 25, ("C",))
        manifest["provider_http_requests"] = len(pacer.requests)
        export(args.output, manifest, rows)
        write(args.output / "review_evidence.json", {r["review_id"]: {
            "sources": r["sources"], "citations": r["citations"], "retrieved_evidence": r["retrieved_evidence"],
            "tool_trace": r["tool_trace"]} for r in rows})
    finally:
        await pacer.transport.aclose()
        await app.store.client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify")
    commands.add_parser("review")
    run = commands.add_parser("held-out")
    run.add_argument("--authorization", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "verify":
        print(json.dumps({"freeze_sha256": digest(FREEZE), **verify_freeze()["corpus"]}, indent=2))
    elif args.command == "review":
        asyncio.run(review())
    else:
        asyncio.run(held_out(args))


if __name__ == "__main__":
    main()
