from pathlib import Path

import pytest

from ml_common import events as ev
from advisor.tools.web_search import FakeWebProvider
from advisor.knowledge.bootstrap import ChunkHit
from tests.helpers import Brain, ask, done, make_app, of_type, text_of

UV_DOCS = [("uv documentation", "https://docs.astral.sh/uv/", "uv is a Python package and project manager.")]


async def test_uv_uses_web_when_kb_cannot_answer():
    web = FakeWebProvider("tavily", UV_DOCS)
    app, _ = await make_app(web={"tavily": web})
    events = await ask(app, "What is uv in Python?")
    assert web.calls == 1
    assert done(events)["evidence_sufficiency"] in {"unrelated", "missing", "insufficient"}
    assert any(source.data["ref"] == "https://docs.astral.sh/uv/" for source in of_type(events, ev.SOURCE))


@pytest.mark.parametrize(("hits", "assessment"), [([], "missing"), ([
    ChunkHit("hint", 1.0, 0.99, 1.0, {"file_id": "hint", "title": "General build tooling",
                                      "heading": "Overview", "ref": "hint.md", "text": "Compare uv and pip later."})
], "insufficient")])
async def test_empty_or_high_similarity_but_insufficient_retrieval_uses_web(monkeypatch, hits, assessment):
    web = FakeWebProvider("tavily", UV_DOCS)
    app, _ = await make_app(web={"tavily": web})

    async def search(*args, **kwargs):
        return hits

    monkeypatch.setattr(app.kb, "search", search)
    events = await ask(app, "What is uv in Python?")
    assert done(events)["evidence_sufficiency"] == assessment
    assert web.calls == 1


async def test_uncertain_evidence_uses_a_bounded_check_before_web(monkeypatch):
    web = FakeWebProvider("tavily", UV_DOCS)
    brain = Brain()
    brain.writer = lambda messages: '{"status":"insufficient"}' if "Judge whether" in messages[0]["content"] else "Answer [S1]."
    app, _ = await make_app(brain, web={"tavily": web})

    async def search(*args, **kwargs):
        return [ChunkHit("hint", 1.0, 0.99, 1.0, {
            "file_id": "hint", "title": "Python and uv", "heading": "Overview",
            "ref": "hint.md", "text": "Compare uv with other Python utilities later.",
        })]

    monkeypatch.setattr(app.kb, "search", search)
    events = await ask(app, "What is uv in Python?")
    assert done(events)["evidence_sufficiency"] == "insufficient"
    assert done(events)["llm_calls"] == 2 and web.calls == 1
    assert "Judge whether" in brain.seen[0]["messages"][0]["content"]


async def test_general_hybrid_search_excludes_programme_material():
    app, _ = await make_app()
    app.kb.kb_dir = str(Path(__file__).resolve().parents[1] / "knowledge_base")
    assert (await app.kb.ensure())["state"] == "ready"
    blocked = "recommendations-semester_based_recommendations"
    unrestricted = await app.kb.search("University of Vavuniya semester recommendations", limit=30)
    assert any(hit.payload["type"] == "curriculum" for hit in unrestricted)
    assert any(hit.payload["file_id"] == blocked for hit in unrestricted)
    general = await app.kb.search("University of Vavuniya semester recommendations", limit=30, include_curriculum=False)
    assert general and all(hit.payload["type"] != "curriculum" and hit.payload["file_id"] != blocked for hit in general)


async def test_ambiguous_uv_uses_context_or_asks():
    web = FakeWebProvider("tavily", UV_DOCS)
    app, brain = await make_app(web={"tavily": web})
    events = await ask(app, "What is uv?")
    assert done(events)["asked"] == "meaning_of_uv" and web.calls == 0 and not brain.seen
    events = await ask(app, "What is uv?", turns=[{"role": "user", "content": "I'm learning Python."}])
    assert done(events)["llm_calls"] > 0 and web.calls == 1


@pytest.mark.parametrize("question", ["Search the web for Docker documentation.", "What is the latest release of Docker?"])
async def test_explicit_and_current_queries_use_web(question):
    web = FakeWebProvider("tavily", [("Docker Docs", "https://docs.docker.com/", "Docker release notes and documentation.")])
    app, _ = await make_app(web={"tavily": web})
    events = await ask(app, question)
    assert web.calls == 1
    assert any(source.data["kind"] == "web" for source in of_type(events, ev.SOURCE))


async def test_fallback_wording_and_unavailable_status():
    app, brain = await make_app(web={"tavily": FakeWebProvider("tavily", fail=True)})
    brain.writer = "I couldn't find that in the sources you provided."
    events = await ask(app, "What is uv in Python?")
    assert "sources you provided" not in text_of(events)
    assert "available sources" in text_of(events)
    assert any(note.data["code"] == "web_search_unavailable" for note in of_type(events, ev.NOTE))


async def test_current_version_must_appear_in_web_evidence():
    web = FakeWebProvider("tavily", [("Docker Docs", "https://docs.docker.com/", "See the documentation for release notes.")])
    app, brain = await make_app(web={"tavily": web})
    brain.writer = "The latest Docker release is v1.2.3. [S1]"
    events = await ask(app, "Is Docker v1.2.3 the latest release?")
    assert "1.2.3" not in text_of(events)
    assert "couldn't verify" in text_of(events)


async def test_personal_context_and_followups_bypass_shared_cache():
    app, brain = await make_app()
    app.rc.update({"cache": {"enabled": True, "threshold": 0.65}})
    q = "What is Docker?"
    await ask(app, q)
    assert done(await ask(app, q))["cache"]
    for user, target in (("alice", "Software Engineering"), ("bob", "DevOps/Cloud")):
        result = done(await ask(app, q, user_id=user, profile={"program_id": "", "target_cluster": target}))
        assert result["cache"] is False
        assert target in brain.seen[-1]["messages"][-1]["content"]
    result = done(await ask(app, q, turns=[{"role": "user", "content": "My earlier question discussed deployment."}]))
    assert result["cache"] is False


async def test_saved_career_preference_requires_an_eligible_provider():
    app, brain = await make_app(personal=False)
    events = await ask(app, "What should I learn next?", user_id="learner",
                       profile={"program_id": "", "target_cluster": "DevOps/Cloud"})
    assert all("DevOps/Cloud" not in str(call["messages"]) for call in brain.seen)
    assert any(note.data["code"] == "personal_dropped" for note in of_type(events, ev.NOTE))


async def test_personal_information_is_not_forwarded_to_web():
    web = FakeWebProvider("tavily", UV_DOCS)
    app, _ = await make_app(web={"tavily": web})
    await ask(app, "Search the web for uv in Python. My email is learner@example.org.")
    assert web.calls == 0
