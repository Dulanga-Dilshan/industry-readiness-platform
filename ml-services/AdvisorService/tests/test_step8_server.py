import asyncio
import json

import grpc
import httpx
import pytest

from advisor.server.grpc_service import ADMIN_METHODS, AdvisorServicer
from advisor.server.proto import advisor_pb2 as pb
from advisor.server.proto import advisor_pb2_grpc as pbg
from advisor.server.rest.api import create_rest_app
from advisor.eval.runner import EvalRunner, check
from ml_common import events as ev
from ml_common.auth import SecretInterceptor
from tests.helpers import make_app

MD = (("x-service-secret", "test-secret"),)
ADMIN = MD + (("x-admin-key", "admin"),)


@pytest.fixture
async def stack():
    app, brain = await make_app()
    srv = grpc.aio.server(interceptors=[SecretInterceptor("test-secret", "admin", ADMIN_METHODS)])
    pbg.add_AdvisorServiceServicer_to_server(AdvisorServicer(app), srv)
    port = srv.add_insecure_port("127.0.0.1:0")
    await srv.start()
    chan = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    yield app, brain, pbg.AdvisorServiceStub(chan)
    await chan.close()
    await srv.stop(None)


async def test_grpc_ask_streams_public_events_only(stack):
    app, brain, stub = stack
    events = [e async for e in stub.Ask(pb.AskRequest(question="What is Docker?", user_id="u1"), metadata=MD)]
    types = [e.type for e in events]
    assert types[-1] == "done" and "token" in types and "source" in types
    assert not {"usage", "model", "tool_calls"} & set(types)
    assert json.loads(events[-1].data_json)["llm_calls"] == 1


async def test_grpc_rejects_mismatched_profile_identity(stack):
    _, brain, stub = stack
    request = pb.AskRequest(question="What is Docker?", user_id="u1", profile=pb.UserProfile(user_id="u2"))
    with pytest.raises(grpc.aio.AioRpcError) as exc:
        async for _ in stub.Ask(request, metadata=MD):
            pass
    assert exc.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    assert not brain.seen


@pytest.mark.parametrize("tier_override", ["", "large"])
async def test_grpc_ask_uses_mistral_when_hosted_models_are_disabled(stack, tier_override):
    app, _, stub = stack
    for name, provider in app.providers.items():
        provider.spec.enabled = name == "ollama-mistral-7b"
    events = [e async for e in stub.Ask(pb.AskRequest(
        question="What is Docker?", user_id="local-only", tier_override=tier_override,
    ), metadata=MD)]
    assert any(event.type == "token" for event in events)
    assert events[-1].type == "done"
    assert app.providers["ollama-mistral-7b"].calls
    assert all(not provider.calls for name, provider in app.providers.items() if name != "ollama-mistral-7b")


async def test_grpc_provider_inventory_does_not_treat_configured_models_as_installed(stack):
    from dataclasses import replace

    from ml_common.providers.ollama import OllamaProvider

    app, _, stub = stack
    requests = []

    def inventory(request):
        requests.append(request.url.path)
        return httpx.Response(200, json={"models": [{"name": "mistral:7b"}, {"name": "nomic-embed-text:latest"}]})

    for name, provider in list(app.providers.items()):
        if name.startswith("ollama-"):
            spec = replace(provider.spec, kind="ollama", enabled=False, base_url="http://ollama")
            app.providers[name] = OllamaProvider(spec, httpx.MockTransport(inventory))

    result = {provider.name: provider for provider in (await stub.ListProviders(pb.Empty(), metadata=ADMIN)).providers}
    assert requests == ["/api/tags"]
    assert not result["ollama-mistral-7b"].enabled and result["ollama-mistral-7b"].model_installed
    assert result["ollama-qwen3-8b"].HasField("model_installed") and not result["ollama-qwen3-8b"].model_installed
    assert not result["groq-gpt-oss-20b"].HasField("model_installed")


async def test_grpc_provider_inventory_reports_active_and_failed_ollama_pulls(stack, tmp_path):
    import os
    from dataclasses import replace

    from ml_common.providers.ollama import OllamaProvider

    app, _, stub = stack
    name = "ollama-mistral-7b"
    spec = replace(app.providers[name].spec, kind="ollama", enabled=True, base_url="http://ollama:11434")
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"models": []}))
    app.providers[name] = OllamaProvider(spec, transport)
    app.settings.ollama_pull_state_dir = str(tmp_path)
    marker = tmp_path / name

    async def state():
        response = await stub.ListProviders(pb.Empty(), metadata=ADMIN)
        return next(provider.pull_state for provider in response.providers if provider.name == name)

    marker.write_text("pulling\n", encoding="utf-8")
    assert await state() == "pulling"
    os.utime(marker, (0, 0))
    assert await state() == ""
    marker.write_text("failed\n", encoding="utf-8")
    assert await state() == "failed"


async def test_grpc_provider_inventory_reports_web_search_configuration(stack, monkeypatch):
    from advisor.tools.tavily import TavilyProvider

    app, _, stub = stack
    app.web.providers["tavily"] = TavilyProvider("TEST_TAVILY_KEY")
    monkeypatch.delenv("TEST_TAVILY_KEY", raising=False)
    result = await stub.ListProviders(pb.Empty(), metadata=ADMIN)
    tavily = next(provider for provider in result.providers if provider.name == "tavily")
    assert tavily.kind == "web_search" and not tavily.enabled and tavily.disabled_reason == "Missing API key"
    monkeypatch.setenv("TEST_TAVILY_KEY", "synthetic-tavily-key")
    result = await stub.ListProviders(pb.Empty(), metadata=ADMIN)
    tavily = next(provider for provider in result.providers if provider.name == "tavily")
    assert tavily.enabled and not tavily.disabled_reason
    assert "synthetic-tavily-key" not in str(result)


async def test_ollama_enable_flags_override_persisted_provider_settings(stack, monkeypatch):
    from advisor.config.settings import Settings

    app, _, stub = stack
    monkeypatch.setenv("OLLAMA_QWEN3_8B", "1")
    monkeypatch.setenv("OLLAMA_MISTRAL_7B", "0")
    app.settings.ollama_enabled = Settings.from_env().ollama_enabled
    app.rc.set_provider("ollama-qwen3-8b", enabled=False)
    app.rc.set_provider("ollama-mistral-7b", enabled=True)
    app.apply_runtime()

    providers = {item.name: item for item in (await stub.ListProviders(pb.Empty(), metadata=ADMIN)).providers}
    assert providers["ollama-qwen3-8b"].enabled and providers["ollama-qwen3-8b"].enabled_managed
    assert not providers["ollama-mistral-7b"].enabled and providers["ollama-mistral-7b"].enabled_managed
    with pytest.raises(grpc.aio.AioRpcError) as exc:
        await stub.SetModel(pb.SetModelRequest(provider="ollama-qwen3-8b", enabled=False), metadata=ADMIN)
    assert exc.value.code() == grpc.StatusCode.INVALID_ARGUMENT


async def test_grpc_cv_comparison_validates_structured_result(stack):
    from ml_common.providers.fake import Ok

    app, _, stub = stack
    for provider in app.providers.values():
        provider.responder = None
        provider.default = Ok(json.dumps({
            "overall_score": 72, "missing": ["SQL"], "changes": ["Clarify your role"],
            "suggestions": ["Build a SQL project"],
        }))
    request = pb.CompareCvRequest(
        job_description="Python and SQL", cv_text="Python developer, name@example.com",
        profile=pb.UserProfile(goals=["Backend roles"]),
    )
    reply = await stub.CompareCv(request, metadata=MD)
    assert reply.overall_score == 72 and list(reply.missing) == ["SQL"]
    messages = [p.calls[-1]["messages"][-1]["content"] for p in app.providers.values() if p.calls]
    assert any("Backend roles" in message and "name@example.com" not in message for message in messages)
    with pytest.raises(grpc.aio.AioRpcError) as exc:
        await stub.CompareCv(pb.CompareCvRequest(), metadata=MD)
    assert exc.value.code() == grpc.StatusCode.INVALID_ARGUMENT


async def test_grpc_cv_comparison_uses_local_skill_coverage_when_providers_cannot_receive_cvs(stack):
    app, _, stub = stack
    for provider in app.providers.values():
        provider.spec.personal_data_ok = False
    request = pb.CompareCvRequest(
        job_description="Work with Python, SQL and HTML/CSS.", job_skills=["Python", "SQL", "HTML/CSS", "python"],
        cv_text="Built Python and HTML applications with CSS and NoSQL.",
    )
    reply = await stub.CompareCv(request, metadata=MD)
    assert reply.skill_coverage and reply.overall_score == 67 and list(reply.missing) == ["SQL"]
    assert all("Example:" in step for step in reply.suggestions)
    assert any("using SQL" in step for step in reply.suggestions)
    assert any("Example:" in change and "SQL" in change for change in reply.changes)
    assert all(not provider.calls for provider in app.providers.values())
    request.ClearField("job_skills")
    request.job_description = "Maintain Python and SQL applications."
    reply = await stub.CompareCv(request, metadata=MD)
    assert reply.skill_coverage and reply.overall_score == 50 and list(reply.missing) == ["SQL"]


async def test_grpc_profile_status_delete_and_extract(stack):
    app, brain, stub = stack
    p = pb.UserProfile(user_id="u1", current_semester="3.1", target_cluster="DevOps/Cloud", goals=["be a cloud engineer"],
                       consent={"store_memory": True},
                       facts=[pb.Fact(id="f1", type="goal", topic="career", text="wants cloud work", confidence=0.9)])
    assert (await stub.UpsertUserProfile(p, metadata=MD)).ok
    assert app.profiles.get("u1")["current_semester"] == "3.1"
    st = await stub.GetStatus(pb.Empty(), metadata=MD)
    assert st.index_state == "ready" and st.curriculum_status == "ok" and st.kb_chunks == 4
    brain.extract = '{"facts":[{"type":"goal","topic":"career","text":"wants cloud work soon","confidence":0.9}],"summary":"Talked about cloud."}'
    res = await stub.ExtractMemories(pb.ExtractRequest(user_id="u1", session_id="s", turns=[
        pb.Turn(role="user", content="I really want cloud work soon after graduating")]), metadata=MD)
    assert not res.skipped and res.facts[0].text == "wants cloud work soon" and res.summary.text == "Talked about cloud."
    assert (await stub.DeleteUser(pb.DeleteUserRequest(user_id="u1"), metadata=MD)).message == "deleted"
    with pytest.raises(grpc.aio.AioRpcError) as e:
        await stub.UpsertUserProfile(pb.UserProfile(), metadata=MD)
    assert e.value.code() == grpc.StatusCode.INVALID_ARGUMENT


async def test_grpc_admin_needs_admin_key_and_changes_models(stack):
    app, brain, stub = stack
    with pytest.raises(grpc.aio.AioRpcError) as e:
        await stub.GetUsage(pb.UsageRequest(), metadata=MD)
    assert e.value.code() == grpc.StatusCode.UNAUTHENTICATED
    cfg = await stub.SetModel(pb.SetModelRequest(tier="small", order=["gemini-flash-lite", "groq-gpt-oss-20b"]), metadata=ADMIN)
    assert list(cfg.tiers[[t.tier for t in cfg.tiers].index("small")].providers) == ["gemini-flash-lite", "groq-gpt-oss-20b"]
    await stub.SetModel(pb.SetModelRequest(provider="groq-gpt-oss-20b", enabled=False), metadata=ADMIN)
    provs = {p.name: p for p in (await stub.ListProviders(pb.Empty(), metadata=ADMIN)).providers}
    assert provs["groq-gpt-oss-20b"].enabled is False
    with pytest.raises(grpc.aio.AioRpcError) as e:
        await stub.SetModel(pb.SetModelRequest(tier="small", order=["nonexistent"]), metadata=ADMIN)
    assert e.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    events = [x async for x in stub.Ask(pb.AskRequest(question="What is Docker?"), metadata=MD)]
    assert json.loads(events[-1].data_json)["providers"] == ["gemini-flash-lite"]      # new order is live, no restart
    usage = await stub.GetUsage(pb.UsageRequest(), metadata=ADMIN)
    assert usage.rows


async def test_grpc_client_cancel_stops_work(stack):
    app, brain, stub = stack
    from ml_common.providers.fake import Slow, Ok
    for p in app.providers.values():
        p.responder = None
        p.script = [Slow(5, Ok("late answer"))] * 3
    call = stub.Ask(pb.AskRequest(question="What is Docker?"), metadata=MD)
    first = await call.read()
    call.cancel()
    await asyncio.sleep(0.2)
    assert first.type == "status"


@pytest.fixture
async def rest():
    app, brain = await make_app()
    api = create_rest_app(app)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://t") as c:
        yield app, brain, c


H = {"X-Service-Secret": "test-secret"}
HA = {**H, "X-Admin-Key": "admin"}


async def test_rest_auth(rest):
    app, brain, c = rest
    assert (await c.get("/advisor/health")).status_code == 200
    assert (await c.get("/advisor/status")).status_code == 401
    assert (await c.get("/advisor/status", headers={"X-Service-Secret": "bad"})).status_code == 401
    assert (await c.get("/advisor/status", headers=H)).status_code == 200
    assert (await c.get("/advisor/admin/usage", headers=H)).status_code == 401
    assert (await c.get("/advisor/admin/usage", headers=HA)).status_code == 200


async def test_prometheus_metrics_are_exposed_without_admin_data(rest):
    app, brain, c = rest
    await c.get("/advisor/health")
    response = await c.get("/metrics")

    assert response.status_code == 200
    assert "http_requests_total" in response.text
    assert 'handler="/advisor/health"' in response.text
    assert "provider" not in response.text


async def test_rest_sse_ask(rest):
    app, brain, c = rest
    async with c.stream("POST", "/advisor/ask", json={"question": "What is Docker?"}, headers=H) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        lines = [json.loads(l[6:]) async for l in r.aiter_lines() if l.startswith("data: ")]
    assert lines[-1]["type"] == "done" and any(l["type"] == "token" for l in lines)


async def test_rest_admin_config_keys_never_returned_and_secrets_refused(rest):
    app, brain, c = rest
    r = await c.get("/advisor/admin/config", headers=HA)
    body = json.dumps(r.json())
    assert "API_KEY" not in body.replace("api_key_env", "") and "test-secret" not in body
    bad = await c.put("/advisor/admin/config", json={"api_key": "x"}, headers=HA)
    assert bad.status_code == 400
    ok = await c.put("/advisor/admin/config", json={"cache": {"enabled": True}}, headers=HA)
    assert ok.json()["cache"]["enabled"] is True


async def test_rest_quota_metrics_faults_validate(rest):
    app, brain, c = rest
    await c.post("/advisor/ask", json={"question": "What is Docker?"}, headers=H)
    q = (await c.get("/advisor/admin/quota", headers=HA)).json()
    assert "groq-gpt-oss-20b" in q
    m = (await c.get("/advisor/admin/metrics", headers=HA)).text
    assert "advisor_requests_total" in m
    f = await c.post("/advisor/admin/faults", json={"provider": "groq-gpt-oss-20b", "kind": "rate_limit"}, headers=HA)
    assert f.json()["pending"]["groq-gpt-oss-20b"] == 1
    r = await c.post("/advisor/ask", json={"question": "What is Docker?"}, headers=H)
    assert "rerouting" in r.text
    v = (await c.post("/advisor/admin/validate", headers=HA)).json()
    assert v["curriculum_status"] == "ok"


async def test_rest_profile_and_delete(rest):
    app, brain, c = rest
    assert (await c.put("/advisor/profile", json={"user_id": "u9", "current_semester": "3.1"}, headers=H)).json()["ok"]
    assert app.profiles.get("u9")
    assert (await c.delete("/advisor/user/u9", headers=H)).json()["deleted"] is True


async def test_eval_runner_passes_on_fakes():
    app, brain = await make_app()
    brain.writer = lambda m: "Software Engineering has 400 postings, 40% of the total [S1]."
    r = EvalRunner(app)
    run_id = r.start({"ids": ["k01", "x01", "x03", "x05", "c02", "d06"]})["run_id"]
    for _ in range(100):
        if r.runs[run_id]["state"] == "done":
            break
        await asyncio.sleep(0.05)
    run = r.runs[run_id]
    assert run["state"] == "done"
    failed = [x for x in run["results"] if not x["passed"]]
    assert failed == [], failed
    assert len(r.load_questions()) >= 30


async def test_legacy_fixture_outages_are_independent_of_earlier_healthy_cases():
    app, _ = await make_app()
    original_cache = app.backend_client.cache
    runner = EvalRunner(app)
    run_id = runner.start({"ids": ["d05", "d06", "a01", "a05"]})["run_id"]
    for _ in range(100):
        run = runner.runs[run_id]
        if run["state"] != "running":
            break
        await asyncio.sleep(0.05)
    assert run["state"] == "done"
    outages = [row for row in run["results"] if row["id"] in {"d06", "a05"}]
    assert len(outages) == 2 and all(row["passed"] for row in outages), outages
    assert app.backend_client.cache is original_cache


async def test_development_eval_route_keeps_the_held_out_split_separate(rest):
    app, _, client = rest
    questions = (await client.get("/advisor/eval/questions?suite=development", headers=HA)).json()
    assert len(questions) == 75 and {q["split"] for q in questions} == {"development"}
    rejected = await client.post("/advisor/eval/run", headers=HA, json={"suite": "held_out"})
    assert rejected.status_code == 422
    rejected = await client.post("/advisor/eval/run", headers=HA, json={"suite": "development", "ids": ["E004"]})
    assert rejected.status_code == 422
    old_limit = app.limiter.per_user
    started = await client.post("/advisor/eval/run", headers=HA, json={"suite": "development", "ids": ["E001"]})
    run_id = started.json()["run_id"]
    for _ in range(100):
        run = (await client.get(f"/advisor/eval/runs/{run_id}", headers=HA)).json()
        if run["state"] != "running":
            break
        await asyncio.sleep(0.05)
    assert run["state"] == "done"
    assert run["summary"]["retrieval"]["eligible"] == 1
    assert run["summary"]["human_review_pending"] == 1
    assert run["results"][0]["id"] == "E001"
    assert app.limiter.per_user == old_limit


async def test_capacity_test():
    app, brain = await make_app()
    res = await EvalRunner(app).capacity_test({"concurrent": 6})
    assert res["errors"] == 0 and res["concurrent"] == 6


def test_check_flags_problems():
    item = {"expect": {"intent": "data", "tools_include": ["get_top_skills"], "sources_min": 1}}
    events = [ev.Event(ev.DONE, {"intent": "knowledge", "tools": [], "llm_calls": 1})]
    fails = check(item, events)
    assert len(fails) == 3
