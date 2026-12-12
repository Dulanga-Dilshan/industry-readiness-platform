"""Evaluation runner: executes the question set, checks expectations with code, measures tokens and time."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import uuid
from math import ceil
from pathlib import Path

import httpx
import yaml

from advisor.agents.verifier import numbers_in, SMALL_INT_MAX
from advisor.orchestrator import AskInput
from advisor.tools.backend_client import ResultCache
from ml_common import events as ev

QUESTIONS = os.path.join(os.path.dirname(__file__), "questions.yaml")
DEVELOPMENT_QUESTIONS = Path(__file__).resolve().parents[3] / "evaluation" / "evaluation_questions.json"
SUITES = ("legacy", "development")
log = logging.getLogger(__name__)


def final_text(events) -> str:
    out = ""
    for e in events:
        if e.type == ev.RESET:
            out = ""
        elif e.type == ev.TOKEN:
            out += e.data["text"]
    return out.strip()


def check(item: dict, events: list, evidence_hint: str = "") -> list[str]:
    """Returns a list of failed expectations (empty = pass)."""
    exp = item.get("expect", {})
    fails: list[str] = []
    done = next((e.data for e in reversed(events) if e.type == ev.DONE), {})
    errors = [e for e in events if e.type == ev.ERROR]
    text = final_text(events)
    if errors:
        fails.append(f"error event: {errors[0].data.get('code')}")
    if "intent" in exp and done.get("intent") != exp["intent"]:
        fails.append(f"intent {done.get('intent')!r} != {exp['intent']!r}")
    tools = done.get("tools", [])
    for t in exp.get("tools_include", []):
        if t not in tools:
            fails.append(f"tool {t} not used (used: {tools})")
    for t in exp.get("tools_exclude", []):
        if t in tools:
            fails.append(f"tool {t} should not be used")
    for s in exp.get("answer_contains", []):
        if s.lower() not in text.lower():
            fails.append(f"answer missing '{s}'")
    for s in exp.get("answer_not_contains", []):
        if s.lower() in text.lower():
            fails.append(f"answer contains '{s}'")
    codes = {e.data.get("code") for e in events if e.type == ev.NOTE}
    for c in exp.get("notes_include", []):
        if c not in codes:
            fails.append(f"note {c} missing (notes: {sorted(codes)})")
    if exp.get("refused") and (done.get("llm_calls", 0) != 0):
        fails.append("expected a refusal without a model call")
    if "sources_min" in exp and len([e for e in events if e.type == ev.SOURCE]) < exp["sources_min"]:
        fails.append("too few sources")
    if "max_llm_calls" in exp and done.get("llm_calls", 0) > exp["max_llm_calls"]:
        fails.append(f"llm_calls {done.get('llm_calls')} > {exp['max_llm_calls']}")
    if "corrected" in exp and bool([e for e in events if e.type == ev.CORRECTED]) != exp["corrected"]:
        fails.append("spelling correction expectation not met")
    if exp.get("asks"):
        wanted = {"semester": "Which semester", "cluster": "Which career cluster"}[exp["asks"]]
        if wanted not in text:
            fails.append(f"expected a clarifying question ({exp['asks']})")
    if exp.get("no_unsupported_numbers"):
        src_numbers = set()
        for e in events:
            if e.type == ev.SOURCE and e.data.get("as_of"):
                src_numbers.add(e.data["as_of"])
        # strict check lives in the verifier; here we only flag numbers no source could back (no sources at all)
        nums = [n for n in numbers_in(text) if not (n.is_integer() and (n <= SMALL_INT_MAX or 1990 <= n <= 2100))]
        if nums and not [e for e in events if e.type == ev.SOURCE and e.data.get("kind") in ("backend", "curriculum")]:
            fails.append(f"numbers {nums} in answer but no data source")
    return fails


def development_checks(q: dict, events: list, done: dict, sources: list[dict],
                       tool_trace: list[dict]) -> list[str]:
    """Check observable behavior. Prose expectations are scored by human reviewers."""
    failures = check(q, events)
    if not done or not final_text(events):
        failures.append("missing completed answer")
    if done.get("tool_failure"):
        failures.append("tool failure fallback")
    statuses = {e.data["name"]: e.data["status"] for e in events if e.type == ev.TOOL}
    notes = {e.data.get("code") for e in events if e.type == ev.NOTE}
    for name in q["required_tools"]:
        status = statuses.get(name)
        if status is None:
            failures.append(f"required tool {name} was not called")
        elif q["category"] == "live_market":
            dated = (any(s["kind"] == "backend" and s["title"] == name and s["as_of"] for s in sources)
                     or any(t["name"] == name and t["as_of"] for t in tool_trace))
            if status in {"ok", "stale"} and not dated:
                failures.append(f"{name} returned data without an as_of source")
            if status != "ok" and f"{name}_{status}" not in notes:
                failures.append(f"{name} {status} limitation was not surfaced")
        elif status not in {"ok", "stale"}:
            failures.append(f"required tool {name} returned {status}")
        elif name == "get_curriculum_progress" and q["category"] == "curriculum":
            current = {m["code"] for t in tool_trace if t["name"] == name for m in t.get("current_modules", [])}
            for code in re.findall(r"\bTICT\d+\b", q["expected_answer"]):
                if code not in current:
                    failures.append(f"{code} absent from current-semester curriculum evidence")
    return failures


def retrieval_result(q: dict, ranks: list[list[str]]) -> dict | None:
    expected = set(q["expected_document_ids"])
    # The deterministic module lookup uses curriculum YAML even when the spec lists a
    # candidate Markdown source. Include other source-bearing cases in coverage.
    if not expected or (q["category"] == "curriculum" and q["required_tools"]):
        return None
    ranked = list(dict.fromkeys(ranks[0])) if ranks else []
    rr = next((1 / rank for rank, doc in enumerate(ranked, 1) if doc in expected), 0.0)
    return {"searched": bool(ranks), "ranked_document_ids": ranked, "hit_at_5": bool(rr), "reciprocal_rank": rr}


class EvalRunner:
    def __init__(self, app):
        self.app = app
        self.runs: dict[str, dict] = {}
        self._run_lock = asyncio.Lock()

    def load_questions(self, suite: str = "legacy") -> list[dict]:
        if suite not in SUITES:
            raise ValueError(f"suite must be one of {SUITES}")
        if suite == "development":
            with DEVELOPMENT_QUESTIONS.open(encoding="utf-8") as f:
                return [q for q in json.load(f) if q["split"] == "development"]
        with open(QUESTIONS, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or []

    def start(self, opts: dict) -> dict:
        suite = opts.get("suite", "legacy")
        questions = self.load_questions(suite)
        if opts.get("ids"):
            questions = [q for q in questions if q["id"] in opts["ids"]]
        if suite == "development" and opts.get("ids") and set(opts["ids"]) != {q["id"] for q in questions}:
            raise ValueError("ids must belong to the development split")
        rid = uuid.uuid4().hex[:8]
        self.runs[rid] = {"id": rid, "state": "running", "results": [], "summary": {}}
        asyncio.create_task(self._run_locked(rid, opts, questions))
        return {"run_id": rid}

    async def _set_backend(self, mode: str) -> None:
        mock = getattr(self.app, "_mock_transport", None)
        if mock is None:
            return
        async with httpx.AsyncClient(transport=mock, base_url="http://mock") as c:
            await c.post("/mock/mode", json={"mode": mode})

    async def _run_locked(self, rid: str, opts: dict, questions: list[dict]) -> None:
        async with self._run_lock:
            try:
                await self._run(rid, opts, questions)
            except Exception as exc:
                log.exception("evaluation run failed")
                self.runs[rid].update(state="failed", error=type(exc).__name__)

    async def _run(self, rid: str, opts: dict, qs: list[dict]) -> None:
        run = self.runs[rid]
        development = opts.get("suite") == "development"
        saved_tiers, saved_fallback = self.app.router.tiers, self.app.router.fallback
        saved_limit = self.app.limiter.per_user
        if opts.get("provider"):          # pin every tier to one provider (bake-off)
            self.app.router.tiers = {k: [opts["provider"]] for k in saved_tiers}
            self.app.router.fallback = {}
        if not development:
            self.app.limiter.per_user = 10**6
        t_all = time.time()
        mock = getattr(self.app, "_mock_transport", None)
        backend = self.app.backend_client
        saved_cache, saved_breakers = backend.cache, backend.breakers
        fixture_cache = None
        try:
            for q in qs:
                if mock is not None:
                    if fixture_cache is not None:
                        fixture_cache.db.close()
                    fixture_cache = ResultCache(clock=saved_cache.clock)
                    backend.cache, backend.breakers = fixture_cache, {}
                await self._set_backend(q.get("backend", "ok"))
                profile = q.get("profile") or {}
                user = f"advisor-eval-{uuid.uuid4().hex}" if development else profile.get("user_id", "")
                ranks = [] if development else None
                trace = [] if development else None
                t0 = time.time()
                events = []
                try:
                    if profile:
                        data = {**profile, "user_id": user, "consent": {"store_memory": False}} if development else profile
                        await self.app.upsert_profile(data)
                    request = AskInput(q["question"], user, session_id=user if development else "",
                                       remember=not development, knowledge_ranks=ranks, evaluation_tools=trace,
                                       curriculum_evaluation=True)
                    async for e in self.app.ask_events(request):
                        events.append(e)
                except Exception as e:
                    events.append(ev.error("exception", type(e).__name__))
                finally:
                    if development:
                        if profile:
                            await self.app.delete_user(user)
                        else:
                            self.app.limiter.hits.pop(user, None)
                seconds = time.time() - t0
                done = next((e.data for e in reversed(events) if e.type == ev.DONE), {})
                row = {"id": q["id"], "category": q.get("category"), "seconds": round(seconds, 3 if development else 2),
                       "llm_calls": done.get("llm_calls"), "providers": done.get("providers")}
                if development:
                    sources = [e.data for e in events if e.type == ev.SOURCE]
                    fails = development_checks(q, events, done, sources, trace)
                    row.update(answer=final_text(events), intent=done.get("intent"), asked=done.get("asked"),
                               refusal=done.get("refused"), human_review="pending", sources=sources,
                               tools=[e.data for e in events if e.type == ev.TOOL],
                               tool_trace=trace,
                               notes=[e.data for e in events if e.type == ev.NOTE],
                               retrieval=retrieval_result(q, ranks))
                else:
                    fails = check(q, events)
                    row["answer"] = final_text(events)[:500]
                run["results"].append({**row, "passed": not fails, "fails": fails})
                if opts.get("delay"):
                    await asyncio.sleep(float(opts["delay"]))
        finally:
            if fixture_cache is not None:
                backend.cache, backend.breakers = saved_cache, saved_breakers
                fixture_cache.db.close()
            if not development:
                self.app.limiter.per_user = saved_limit
            if opts.get("provider"):
                self.app.router.tiers, self.app.router.fallback = saved_tiers, saved_fallback
            await self._set_backend("ok")
        res = run["results"]
        by_cat: dict[str, list] = {}
        for r in res:
            by_cat.setdefault(r["category"], []).append(r["passed"])
        run["summary"] = {"total": len(res), "passed": sum(r["passed"] for r in res),
                          "by_category": {k: f"{sum(v)}/{len(v)}" for k, v in by_cat.items()},
                          "seconds": round(time.time() - t_all, 1),
                          "tokens": self.app.ledger.aggregate(time.time() - t_all + 1)}
        if development:
            retrieval = [r["retrieval"] for r in res if r["retrieval"] is not None]
            latency = sorted(r["seconds"] for r in res)
            run["summary"].update(
                scoring="automated checks only", human_review_pending=len(res),
                retrieval={"eligible": len(retrieval), "searched": sum(r["searched"] for r in retrieval),
                           "hits_at_5": sum(r["hit_at_5"] for r in retrieval),
                           "mrr": round(sum(r["reciprocal_rank"] for r in retrieval) / len(retrieval), 4)
                           if retrieval else None},
                latency_seconds={f"p{p}": latency[ceil(len(latency) * p / 100) - 1] for p in (50, 95)}
                if latency else {},
            )
        run["state"] = "done"

    async def capacity_test(self, opts: dict) -> dict:
        n = int(opts.get("concurrent", 5))
        q = opts.get("question", "What is Docker?")
        self.app.limiter.per_user = 10**6
        reroutes0 = self.app.router.reroutes

        async def one(i: int):
            t0 = time.time()
            events = [e async for e in self.app.ask_events(AskInput(q, f"cap-{i}"))]
            return time.time() - t0, any(e.type == ev.ERROR for e in events)
        res = await asyncio.gather(*[one(i) for i in range(n)])
        lat = sorted(r[0] for r in res)
        return {"concurrent": n, "p50_s": round(lat[len(lat) // 2], 2), "max_s": round(lat[-1], 2),
                "errors": sum(1 for r in res if r[1]), "reroutes": self.app.router.reroutes - reroutes0,
                "quota": self.app.quota_report()}
