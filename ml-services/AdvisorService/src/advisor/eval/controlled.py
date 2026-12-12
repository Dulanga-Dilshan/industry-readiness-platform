"""Run and audit the pinned-model A/B/C comparison on the development split."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

from advisor.agents.evidence import build_evidence
from advisor.agents.triage import HANDBOOK_LOOKUP, detect_cluster
from advisor.app import AdvisorApp
from advisor.config.settings import Settings
from advisor.curriculum.validator import load_curriculum
from advisor.eval.research import BASELINE_INSTRUCTION, COMPARISON_CATEGORIES, digest, export
from advisor.eval.runner import EvalRunner, development_checks, final_text, retrieval_result
from advisor.knowledge.bootstrap import validate_dir
from advisor.orchestrator import AskInput
from advisor.prompts import DIR, all_versions, load_prompt
from advisor.safety.guardrails import scrub_output
from advisor.tools.base import ToolContext
from ml_common import events as ev
from ml_common.providers.budget import Prompt
from ml_common.providers.router import ChatRequest
from ml_common.quota.headers import parse_duration
from ml_common.vectorstore.qdrant_store import QdrantVectorStore
from mock_backend.app import create_app

ORDER = ("C", "A", "B")
CITATION = re.compile(r"\[S\d+\]|【S\d+】")


def append_json(path: Path, value: dict) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False) + "\n")


class PacedTransport(httpx.AsyncBaseTransport):
    """Space actual model requests, including internal C calls. Never retry HTTP here."""

    def __init__(self, interval: float, journal: Path):
        self.interval = interval
        self.journal = journal
        self.transport = httpx.AsyncHTTPTransport()
        self.not_before = 0.0
        self.attempt_id = ""
        self.requests: list[dict] = []

    async def wait(self, cooldown: float = 0.0) -> None:
        wait_seconds = max(cooldown, self.not_before - time.monotonic())
        if wait_seconds > 0:
            await asyncio.sleep(wait_seconds)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        queued = time.monotonic()
        await self.wait()
        start = time.monotonic()
        self.not_before = start + self.interval
        body = json.loads(request.content)
        cfg = body.get("generationConfig", {})
        row = {"attempt_id": self.attempt_id, "started_utc": datetime.now(timezone.utc).isoformat(),
               "endpoint": request.url.path, "temperature": cfg.get("temperature", body.get("temperature")),
               "max_output_tokens": cfg.get("maxOutputTokens", body.get("max_tokens")),
               "pace_wait_s": round(start - queued, 3)}
        try:
            response = await self.transport.handle_async_request(request)
            row["http_status"] = response.status_code
            if response.status_code == 429:
                delay = max(65.0, parse_duration(response.headers.get("retry-after")) or 0.0)
                self.not_before = max(self.not_before, time.monotonic() + delay)
                self.interval *= 1.25
                row["rate_limit_backoff_s"] = delay
                row["subsequent_interval_s"] = self.interval
            return response
        except Exception as error:
            row["error"] = type(error).__name__
            raise
        finally:
            row["time_to_headers_s"] = round(time.monotonic() - start, 3)
            self.requests.append(row)
            append_json(self.journal, row)

    async def aclose(self) -> None:
        # Each adapter call closes its AsyncClient. This shared transport outlives those clients.
        pass


def cohort(ids: list[str] | None) -> list[dict]:
    questions = [q for q in EvalRunner(None).load_questions("development") if q["category"] in COMPARISON_CATEGORIES
                 and not q["required_tools"] and not q.get("profile")]
    if ids:
        questions = [q for q in questions if q["id"] in ids]
        if {q["id"] for q in questions} != set(ids):
            raise ValueError("some selected IDs are outside the applicable development cohort")
    elif len(questions) != 47:
        raise ValueError("the comparison protocol expects 47 development cases")
    return questions


def evidence_for_review(candidates: list[list[dict]], sources: list[dict]) -> list[dict]:
    return [{**hit, "source_markers": [s["id"] for s in sources if hit["selected_by_tool"] and s["ref"] == hit["ref"]]}
            for batch in candidates for hit in batch]


async def attempt(app: AdvisorApp, q: dict, arm: str, provider: str, pacer: PacedTransport,
                  number: int, secrets: list[str]) -> dict:
    attempt_id = f"{q['id']}-{arm}-{number}"
    pacer.attempt_id = attempt_id
    prior = len(pacer.requests)
    started = time.monotonic()
    timestamp = datetime.now(timezone.utc).isoformat()
    ranks: list[list[str]] = []
    candidates: list[list[dict]] = []
    tool_trace: list[dict] = []
    events = []
    sources = []
    failures = []
    done = {}
    try:
        if arm == "C":
            request = AskInput(q["question"], f"comparison-{attempt_id}", session_id=attempt_id, remember=False,
                               knowledge_ranks=ranks, evaluation_tools=tool_trace, knowledge_candidates=candidates,
                               curriculum_evaluation=True)
            profile = q.get("profile")
            try:
                if profile:
                    await app.upsert_profile({**profile, "user_id": request.user_id, "consent": {"store_memory": False}})
                async for event in app.ask_events(request):
                    events.append(event)
            finally:
                if profile:
                    await app.delete_user(request.user_id)
                else:
                    app.limiter.hits.pop(request.user_id, None)
            done = next((event.data for event in reversed(events) if event.type == ev.DONE), {})
            sources = [event.data for event in events if event.type == ev.SOURCE]
            failures.extend(development_checks(q, events, done, sources, tool_trace))
        else:
            ctx = ToolContext(knowledge_ranks=ranks, knowledge_candidates=candidates)
            if arm == "B":
                args = {"query": q["question"][:200]}
                if cluster := detect_cluster(q["question"]):
                    args["cluster"] = cluster
                if HANDBOOK_LOOKUP.search(q["question"]):
                    args["type"] = "curriculum"
                lookup = await app.registry.execute("search_knowledge", args, ctx)
                tool_trace.append({"name": "search_knowledge", "args": args, "status": lookup.status})
                if lookup.status in ("error", "unavailable"):
                    failures.append(f"retrieval_{lookup.status}")
            evidence = build_evidence(ctx.results, [], [])
            sources = evidence.sources
            system = load_prompt("system_core") + "\n\n" + BASELINE_INSTRUCTION + app.rc.get("output_format")
            request = ChatRequest("comparison", Prompt(system, q["question"], blocks=evidence.blocks),
                                  max_tokens=app.rc.get("budgets", "max_output_tokens", "writer"),
                                  temperature=0.2, agent="writer", visible=True)
            async for event in app.router.stream(request):
                events.append(event)
    except Exception as error:
        failures.append(type(error).__name__)

    answer, leaked = scrub_output(final_text(events), secrets)
    if not answer and "missing completed answer" not in failures:
        failures.append("missing completed answer")
    if leaked:
        failures.append("secret_redacted")
    revisions = [scrub_output(final_text(events[:i]), secrets)[0] for i, event in enumerate(events) if event.type == ev.RESET]
    call_logs = pacer.requests[prior:]
    # Record operational status separately from human rubric judgments.
    return {"attempt_id": attempt_id, "attempt": number, "started_utc": timestamp,
            "id": q["id"], "question": q["question"], "category": q["category"], "arm": arm,
            "passed": not failures, "fails": failures, "seconds": round(time.monotonic() - started, 3),
            "answer": answer, "discarded_stream_drafts": revisions,
            "citations": list(dict.fromkeys(CITATION.findall(answer))), "sources": sources,
            "retrieval": retrieval_result(q, ranks) if arm != "A" else None,
            "retrieved_evidence": evidence_for_review(candidates, sources),
            "tool_trace": tool_trace, "provider": provider, "model": app.providers[provider].spec.model,
            "http_requests": len(call_logs), "intent": done.get("intent"), "llm_calls": done.get("llm_calls"),
            "notes": [event.data for event in events if event.type == ev.NOTE],
            "usage": [event.data for event in events if event.type == ev.USAGE]}


def summarize(arms: list[dict], selected: list[dict], total: int, configurations=("A", "B", "C")) -> dict:
    summary = {}
    for arm in configurations:
        attempts = [r for r in arms if r["arm"] == arm]
        chosen = [r for r in selected if r["arm"] == arm]
        first = [r for r in attempts if r["attempt"] == 1]
        found = [r["retrieval"] for r in first if r["retrieval"] is not None]
        latency = sorted(r["seconds"] for r in first)
        summary[arm] = {
            "eligible_cases": total, "first_attempt_success": sum(r["passed"] for r in first),
            "retry_assisted_success": sum(r["passed"] and r["attempt"] > 1 for r in chosen),
            "final_success": sum(r["passed"] for r in chosen), "total_attempts": len(attempts),
            "failed_attempts": sum(not r["passed"] for r in attempts),
            "first_attempt_latency_s": {f"p{p}": latency[math.ceil(len(latency) * p / 100) - 1] for p in (50, 95)},
            "first_attempt_retrieval": {"eligible": len(found), "searched": sum(r["searched"] for r in found),
                                        "hits_at_5": sum(r["hit_at_5"] for r in found),
                                        "mrr": sum(r["reciprocal_rank"] for r in found) / len(found)}
            if found else None,
        }
    return summary


async def run(args) -> dict:
    settings = Settings.from_env()
    if errors := settings.validate():
        raise ValueError("; ".join(errors))
    if not settings.qdrant_url and not settings.use_fakes:
        raise ValueError("set QDRANT_URL to a dedicated evaluation server")
    as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
    if as_of.tzinfo is None or args.interval < 0 or args.retries < 0:
        raise ValueError("use a timezone-aware fixture timestamp and nonnegative pacing/retry settings")
    if not settings.use_fakes and args.interval <= 0:
        raise ValueError("live comparison requires request pacing")
    questions = cohort(args.ids)
    args.output.mkdir(parents=True, exist_ok=False)
    pacer = PacedTransport(args.interval, args.output / "provider_requests.jsonl")
    fixture = httpx.ASGITransport(app=create_app(settings.service_secret, clock=lambda: as_of))
    app = AdvisorApp(settings, backend_transport=fixture, web_providers={}, provider_transport=pacer)
    app.backend_client.wall = as_of.timestamp
    started = time.monotonic()
    try:
        provider = app.providers.get(args.provider)
        if provider is None or not provider.spec.enabled:
            raise ValueError("pinned provider is unavailable")
        provider.spec.model = args.model
        app.router.tiers = {name: [args.provider] for name in (*app.router.tiers, "comparison")}
        app.router.fallback = {}
        secrets = [settings.service_secret, settings.admin_key, os.environ.get(provider.spec.api_key_env or "", "")]
        curriculum = load_curriculum(settings.curriculum_path, settings.glossary_path)
        knowledge_issues = [str(issue) for issue in validate_dir(settings.knowledge_dir)]
        if curriculum.status != "ok" or knowledge_issues:
            raise ValueError("knowledge or curriculum validation failed")
        if (await app.reindex(force=True))["state"] != "ready":
            raise RuntimeError("knowledge index did not reach ready")
        points = await app.store.scroll(app.kb.collection)
        if {p.id for p in points} != app.kb.chunks.keys():
            raise RuntimeError("Qdrant points differ from admitted knowledge chunks")
        manifest = {"run_id": uuid.uuid4().hex[:12], "mode": "fake" if settings.use_fakes else "real",
                    "split": "development", "cohort_ids": [q["id"] for q in questions],
                    "question_set_hash": hashlib.sha256(json.dumps(questions, sort_keys=True).encode()).hexdigest(),
                    "provider": args.provider, "model": provider.spec.model, "reported_model_version": args.model_version,
                    "writer_temperature": 0.2, "writer_max_output_tokens": app.rc.get("budgets", "max_output_tokens", "writer"),
                    "writer_render_token_cap": provider.spec.request_token_cap,
                    "fixture_as_of": as_of.isoformat(), "web_enabled": False, "semantic_cache_bypassed": True,
                    "request_interval_s": args.interval, "max_case_retries": args.retries,
                    "first_attempt_order": "C cohort, then paired A/B in cohort order",
                    "baseline_prompt_addition": BASELINE_INSTRUCTION, "effective_tiers": app.router.tiers, "effective_fallback": {},
                    "runtime": app.rc.snapshot(), "prompt_versions": all_versions(),
                    "prompt_hashes": {p.name: digest(p) for p in sorted(Path(DIR).glob("*.md"))},
                    "curriculum_hash": digest(settings.curriculum_path), "glossary_hash": digest(settings.glossary_path),
                    "index": app.kb.info(), "qdrant_mode": "server" if settings.qdrant_url else "in_process",
                    "indexed_document_ids": sorted({p.payload["file_id"] for p in points})}
        (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        if not settings.use_fakes:
            pacer.attempt_id = "preflight"
            probe = await app.router.complete(ChatRequest(
                "comparison", Prompt("Answer briefly.", "Reply with OK."),
                max_tokens=manifest["writer_max_output_tokens"], temperature=0.2, agent="comparison_preflight",
            ))
            if not probe.text.strip():
                raise RuntimeError("pinned provider returned an empty preflight response")
        pending = [(q, "C") for q in questions] + [(q, arm) for q in questions for arm in ORDER[1:]]
        attempts: list[dict] = []
        selected: dict[tuple[str, str], dict] = {}
        for number in range(1, args.retries + 2):
            failed = []
            for q, arm in pending:
                await pacer.wait(app.health.cooldown_left(args.provider))
                row = await attempt(app, q, arm, args.provider, pacer, number, secrets)
                append_json(args.output / "attempts.jsonl", row)
                attempts.append(row)
                selected[(q["id"], arm)] = row
                if not row["passed"]:
                    failed.append((q, arm))
                print(f"{row['attempt_id']} {'completed' if row['passed'] else 'failed'}", flush=True)
            pending = failed
            if not pending:
                break
        rows = list(selected.values())
        manifest["summary"] = summarize(attempts, rows, len(questions))
        manifest["elapsed_s"] = round(time.monotonic() - started, 1)
        manifest["provider_http_requests"] = len(pacer.requests)
        export(args.output, manifest, rows)
        review_evidence = {r["review_id"]: {"sources": r["sources"], "citations": r["citations"],
                                             "retrieved_evidence": r["retrieved_evidence"]} for r in rows}
        (args.output / "review_evidence.json").write_text(json.dumps(review_evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        return manifest["summary"]
    finally:
        await pacer.transport.aclose()
        if isinstance(app.store, QdrantVectorStore):
            await app.store.client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--model-version")
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--interval", type=float, default=4.5)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--ids", nargs="+", help="Optional development IDs for a smoke test")
    print(json.dumps(asyncio.run(run(parser.parse_args())), indent=2))


if __name__ == "__main__":
    main()
