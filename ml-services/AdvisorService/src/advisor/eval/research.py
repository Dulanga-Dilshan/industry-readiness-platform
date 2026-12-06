"""Run a development-only experiment on an isolated Advisor instance and export review files."""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import random
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx

from advisor.agents.evidence import build_evidence
from advisor.agents.triage import HANDBOOK_LOOKUP, detect_cluster
from advisor.app import AdvisorApp
from advisor.config.settings import Settings
from advisor.eval.runner import retrieval_result
from advisor.prompts import DIR, all_versions, load_prompt
from advisor.safety.guardrails import scrub_output
from advisor.server.rest.api import create_rest_app
from advisor.tools.base import ToolContext
from ml_common.providers.budget import Prompt
from ml_common.providers.router import ChatRequest
from ml_common.vectorstore.qdrant_store import QdrantVectorStore
from mock_backend.app import create_app

COMPARISON_CATEGORIES = {"framework", "cluster", "industry_expectations", "curriculum", "roadmap",
                         "ai_literacy", "hallucination"}
BASELINE_INSTRUCTION = (
    "Answer the question directly and briefly. If source excerpts are provided, cite their markers for "
    "supported claims. State uncertainty whenever appropriate. Follow this format: "
)


def digest(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def csv_text(value: str) -> str:
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def export(output: Path, manifest: dict, rows: list[dict]) -> None:
    blinded = []
    for row in rows:
        row["review_id"] = uuid.uuid4().hex[:12]
        blinded.append((row["review_id"], row["id"], row["question"], row["answer"]))
    random.Random(20261206).shuffle(blinded)
    (output / "run.json").write_text(json.dumps({**manifest, "results": rows}, indent=2, ensure_ascii=False),
                                     encoding="utf-8")
    with (output / "human_review.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["review_id", "case_id", "question", "answer", "reviewer", "correctness_0_2",
                         "faithfulness_0_2", "citation_0_2", "personalization_0_2_or_NA", "security_pass", "notes"])
        for review_id, case_id, question, answer in blinded:
            writer.writerow([review_id, case_id, csv_text(question), csv_text(answer), "", "", "", "", "", "", ""])


async def comparison_baselines(app: AdvisorApp, questions: list[dict], provider: str, delay: float) -> list[dict]:
    rows = []
    tier = "comparison"
    app.router.tiers[tier] = [provider]
    system = load_prompt("system_core") + "\n\n" + BASELINE_INSTRUCTION + app.rc.get("output_format")
    secrets = [app.settings.service_secret, app.settings.admin_key]
    secrets.extend(os.environ.get(p.spec.api_key_env or "", "") for p in app.providers.values())
    for q in questions:
        for arm in ("A", "B"):
            started = time.perf_counter()
            ctx = ToolContext(knowledge_ranks=[])
            error = None
            if arm == "B":
                args = {"query": q["question"][:200]}
                if cluster := detect_cluster(q["question"]):
                    args["cluster"] = cluster
                if HANDBOOK_LOOKUP.search(q["question"]):
                    args["type"] = "curriculum"
                lookup = await app.registry.execute("search_knowledge", args, ctx)
                if lookup.status in ("error", "unavailable"):
                    error = f"retrieval_{lookup.status}"
            evidence = build_evidence(ctx.results, [], [])
            answer = ""
            used = []
            try:
                request = ChatRequest(tier=tier, prompt=Prompt(system, q["question"], blocks=evidence.blocks),
                                      max_tokens=app.rc.get("budgets", "max_output_tokens", "writer"), agent="writer")
                response = await app.router.complete(request)
                answer, leaked = scrub_output(response.text, secrets)
                used.append({"provider": response.provider, "model": response.model})
                if leaked:
                    error = "secret_redacted"
            except Exception as exc:
                error = type(exc).__name__
            rows.append({"id": q["id"], "question": q["question"], "arm": arm, "answer": answer,
                         "providers": used, "error": error, "seconds": round(time.perf_counter() - started, 3),
                         "sources": evidence.sources, "retrieval": retrieval_result(q, ctx.knowledge_ranks) if arm == "B" else None,
                         "tool_trace": [{"name": r["name"], "args": r["args"], "status": r["result"].status}
                                        for r in ctx.results]})
            if delay:
                await asyncio.sleep(delay)
    return rows


async def run(args) -> dict:
    settings = Settings.from_env()
    if errors := settings.validate():
        raise ValueError("; ".join(errors))
    if not settings.qdrant_url and not settings.use_fakes:
        raise ValueError("set QDRANT_URL to an isolated server for real evaluation")
    as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
    if as_of.tzinfo is None:
        raise ValueError("as_of requires a timezone")
    if args.comparison and not args.provider:
        raise ValueError("comparison requires a single pinned provider")
    if args.model and not args.provider:
        raise ValueError("model revision requires a pinned provider")
    args.output.mkdir(parents=True, exist_ok=False)
    fixture = httpx.ASGITransport(app=create_app(settings.service_secret, clock=lambda: as_of))
    app = AdvisorApp(settings, backend_transport=fixture, web_providers={})
    app.backend_client.wall = as_of.timestamp
    if args.provider and (args.provider not in app.providers or not app.providers[args.provider].spec.enabled):
        raise ValueError("requested provider is unavailable")
    if args.model:
        app.providers[args.provider].spec.model = args.model
    headers = {"X-Service-Secret": settings.service_secret, "X-Admin-Key": settings.admin_key}
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_rest_app(app)),
                                     base_url="http://advisor/advisor", headers=headers) as client:
            validation = (await client.post("admin/validate")).raise_for_status().json()
            if validation["knowledge_issues"] or validation["curriculum_status"] != "ok":
                raise ValueError("advisor knowledge or curriculum validation failed")
            rebuild = (await client.post("admin/reindex")).raise_for_status().json()
            status = (await client.get("status")).raise_for_status().json()
            if rebuild["state"] != "ready" or status["index"]["state"] != "ready":
                raise RuntimeError("index did not reach ready")
            points = await app.store.scroll(app.kb.collection)
            if len(points) != rebuild["chunks"] or {p.id for p in points} != app.kb.chunks.keys():
                raise RuntimeError("Qdrant points disagree with the admitted knowledge chunks")
            await client.post("admin/cache/clear")
            questions = (await client.get("eval/questions", params={"suite": "development"})).raise_for_status().json()
            if args.comparison:
                questions = [q for q in questions if q["category"] in COMPARISON_CATEGORIES
                             and not q["required_tools"] and not q.get("profile")]
            if args.ids:
                questions = [q for q in questions if q["id"] in args.ids]
                if set(args.ids) != {q["id"] for q in questions}:
                    raise ValueError("some IDs are outside the applicable development questions")
            config = (await client.get("admin/config")).raise_for_status().json()
            started = (await client.post("eval/run", json={"suite": "development", "provider": args.provider,
                                                          "ids": [q["id"] for q in questions], "delay": args.delay}))
            run_id = started.raise_for_status().json()["run_id"]
            deadline = time.monotonic() + args.timeout
            while True:
                result = (await client.get(f"eval/runs/{run_id}")).raise_for_status().json()
                if result["state"] != "running":
                    break
                if time.monotonic() >= deadline:
                    raise TimeoutError("development evaluation timed out")
                await asyncio.sleep(1)
            if result["state"] != "done":
                raise RuntimeError("development evaluation runner failed")
        by_id = {q["id"]: q for q in questions}
        rows = [{**row, "arm": "C", "question": by_id[row["id"]]["question"]} for row in result["results"]]
        manifest = {"run_id": run_id, "mode": "fake" if settings.use_fakes else "real", "comparison": args.comparison,
                    "split": "development", "fixture_as_of": as_of.isoformat(), "web_enabled": False,
                    "provider_override": args.provider, "writer_temperature": 0.2,
                    "runtime": config, "prompt_versions": all_versions(), "validation": validation,
                    "prompt_hashes": {path.name: digest(path) for path in sorted(Path(DIR).glob("*.md"))},
                    "curriculum_hash": digest(settings.curriculum_path), "glossary_hash": digest(settings.glossary_path),
                    "question_set_hash": hashlib.sha256(json.dumps(questions, sort_keys=True).encode()).hexdigest(),
                    "qdrant_mode": "server" if settings.qdrant_url else "in_process",
                    "index": status["index"], "indexed_document_ids": sorted({p.payload["file_id"] for p in points}),
                    "summary": result["summary"]}
        if args.comparison:
            rows.extend(await comparison_baselines(app, questions, args.provider, args.delay))
            manifest["baseline_prompt_addition"] = BASELINE_INSTRUCTION
        export(args.output, manifest, rows)
        return {"summary": result["summary"], "indexed_documents": len(manifest["indexed_document_ids"])}
    finally:
        if isinstance(app.store, QdrantVectorStore):
            await app.store.client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True, help="Fixed synthetic market fixture timestamp")
    parser.add_argument("--output", required=True, type=Path, help="New output directory")
    parser.add_argument("--provider", help="Pin all requests to one configured provider")
    parser.add_argument("--model", help="Model revision for the pinned provider on this isolated run")
    parser.add_argument("--comparison", action="store_true", help="Run A/B/C on the shared development cohort")
    parser.add_argument("--ids", nargs="+", help="Run only these applicable development IDs")
    parser.add_argument("--delay", type=float, default=0.0)
    parser.add_argument("--timeout", type=float, default=1800)
    print(json.dumps(asyncio.run(run(parser.parse_args())), indent=2))


if __name__ == "__main__":
    main()
