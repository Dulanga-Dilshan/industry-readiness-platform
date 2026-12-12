import asyncio
import json

import grpc

from services import advisor_service
from services.grpc.advisor_client import AdvisorClient


def parse_sse(text: str) -> list[tuple[str, dict]]:
    frames = []
    for block in text.strip().split("\n\n"):
        lines = block.split("\n")
        event = lines[0].removeprefix("event: ")
        data = "\n".join(l.removeprefix("data: ") for l in lines[1:])
        frames.append((event, json.loads(data) if data else {}))
    return frames


async def ask(client, headers, question="what is demand for data jobs?", **extra):
    return await client.post("/api/v1/advisor/ask", json={"question": question, **extra}, headers=headers)


async def test_ask_requires_login(client):
    assert (await client.post("/api/v1/advisor/ask", json={"question": "hi"})).status_code == 401


async def test_chat_websocket_requires_login_and_streams_authenticated_question(app, student, advisor):
    user_id, headers = student

    async def exchange(payload):
        incoming = asyncio.Queue()
        incoming.put_nowait({"type": "websocket.connect"})
        incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(payload)})
        outgoing = []

        async def send(message):
            outgoing.append(message)

        await asyncio.wait_for(app({
            "type": "websocket", "scheme": "ws", "path": "/api/v1/advisor/chat", "root_path": "",
            "query_string": b"", "headers": [], "subprotocols": [],
        }, incoming.get, send), timeout=5)
        assert outgoing[0]["type"] == "websocket.accept"
        assert outgoing[-1]["type"] == "websocket.close"
        return [json.loads(message["text"]) for message in outgoing[1:-1]]

    events = await exchange({"question": "Hello"})
    assert events[0]["event"] == "request_error" and events[0]["data"]["status"] == 401
    assert advisor.fake.asks == []
    events = await exchange({"token": headers["Authorization"].split()[1], "question": "Hello"})
    assert [event["event"] for event in events] == ["session", "status", "token", "token", "done"]
    assert advisor.fake.asks[0].user_id == user_id


async def test_events_are_relayed_unchanged(client, student, advisor):
    _, h = student
    advisor.fake.events = [("status", {"text": "thinking"}), ("token", {"text": "Hi"}), ("reset", {}),
                           ("token", {"text": "Hello"}), ("source", {"title": "KB"}), ("done", {})]
    r = await ask(client, h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert [e for e, _ in parse_sse(r.text)] == ["status", "token", "reset", "token", "source", "done"]
    assert r.headers["x-session-id"]


async def test_user_id_comes_from_the_session_not_the_body(client, student, advisor):
    user_id, h = student
    r = await client.post("/api/v1/advisor/ask",
                          json={"question": "hi", "user_id": "someone-else", "session_id": "abc"}, headers=h)
    assert r.status_code == 200
    assert advisor.fake.asks[-1].user_id == user_id  # extra body fields are ignored


async def test_profile_is_pushed_before_the_first_question(client, student, advisor):
    user_id, h = student
    await client.put("/api/v1/me/profile", json={"current_semester": "2.2"}, headers=h)
    advisor.fake.profiles.clear()
    await ask(client, h)  # synced flag is already set from the PUT: no second push
    assert advisor.fake.profiles == []


async def test_lazy_resync_when_flag_missing(client, student, advisor, redis):
    user_id, h = student
    await client.put("/api/v1/me/profile",
                     json={"university": "vavuniya", "faculty": "technological_studies", "current_semester": "2.2"},
                     headers=h)
    await redis.delete(f"advisor:synced:{user_id}")
    advisor.fake.profiles.clear()
    await ask(client, h)
    assert len(advisor.fake.profiles) == 1 and advisor.fake.profiles[0].current_semester == "2.2"


async def test_unconfirmed_legacy_semester_does_not_enable_curriculum(client, student, advisor):
    _, h = student
    await client.put("/api/v1/me/profile", json={"current_semester": "2.2"}, headers=h)
    response = await ask(client, h, "What are my modules?", profile={"program_id": "UOV-BICT-HONS"})
    assert response.status_code == 200
    assert advisor.fake.asks[-1].HasField("profile")
    assert advisor.fake.asks[-1].profile.program_id == advisor.fake.asks[-1].profile.current_semester == ""


async def test_last_turns_are_passed_back_per_session(client, student, advisor):
    _, h = student
    first = await ask(client, h, "first question", session_id="s1")
    assert first.status_code == 200
    await ask(client, h, "second question", session_id="s1")
    turns = [(t.role, t.content) for t in advisor.fake.asks[-1].turns]
    assert turns == [("user", "first question"), ("assistant", "Hello world")]
    await ask(client, h, "other session", session_id="s2")
    assert list(advisor.fake.asks[-1].turns) == []


async def test_sessions_are_private_between_students(client, student, make_user, advisor):
    _, h1 = student
    await ask(client, h1, "my secret question", session_id="shared-id")
    _, h2 = await make_user("other@example.com")
    await ask(client, h2, "hello", session_id="shared-id")
    assert list(advisor.fake.asks[-1].turns) == []


async def test_profile_change_does_not_replay_old_academic_context(client, student, advisor):
    _, headers = student
    saved = await client.put("/api/v1/me/profile", json={
        "university": "vavuniya", "faculty": "technological_studies", "current_semester": "2.2",
    }, headers=headers)
    assert saved.status_code == 200
    await ask(client, headers, "What modules are in my semester?", session_id="s1")
    assert advisor.fake.asks[-1].profile.current_semester == "2.2"
    saved = await client.put("/api/v1/me/profile", json={"university": "not_enrolled"}, headers=headers)
    assert saved.status_code == 200
    await ask(client, headers, "What about the next one?", session_id="s1")
    assert list(advisor.fake.asks[-1].turns) == []
    assert advisor.fake.asks[-1].profile.program_id == ""


async def test_reset_discards_text_before_history_is_stored(client, student, advisor):
    _, h = student
    advisor.fake.events = [("token", {"text": "draft"}), ("reset", {}), ("token", {"text": "final"}), ("done", {})]
    await ask(client, h, "q1", session_id="s1")
    await ask(client, h, "q2", session_id="s1")
    assert advisor.fake.asks[-1].turns[1].content == "final"


async def test_failed_answers_are_not_remembered(client, student, advisor):
    _, h = student
    advisor.fake.events = [("token", {"text": "part"}), ("error", {"code": "x", "retryable": True})]
    await ask(client, h, "q1", session_id="s1")
    await ask(client, h, "q2", session_id="s1")
    assert list(advisor.fake.asks[-1].turns) == []


async def test_advisor_down_gives_sse_error_and_site_keeps_working(client, app, student):
    _, h = student
    app.state.advisor = AdvisorClient("127.0.0.1:1", "s", "a")
    r = await ask(client, h)
    assert r.status_code == 200
    events = parse_sse(r.text)
    assert events[-1][0] == "error" and events[-1][1]["retryable"] is True
    assert (await client.get("/api/v1/me", headers=h)).status_code == 200


async def test_question_validation(client, student):
    _, h = student
    assert (await ask(client, h, "")).status_code == 422
    assert (await ask(client, h, "x" * 2001)).status_code == 422
    assert (await ask(client, h, "ok", session_id="bad id!")).status_code == 422


async def test_rate_limit(client, student):
    _, h = student
    codes = [(await ask(client, h)).status_code for _ in range(12)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


async def test_browser_disconnect_cancels_the_advisor_call(advisor, redis):
    """Closing the stream must cancel the gRPC call so the advisor stops spending quota."""
    advisor.fake.hang = True
    stream = advisor_service.relay(advisor, advisor_service.ChatHistory(redis),
                                   user_id="u1", session_id="s1", question="q")
    first = await anext(stream)
    assert first.startswith("event: status")
    await stream.aclose()  # what Starlette does when the client goes away
    import asyncio
    await asyncio.wait_for(advisor.fake.cancelled.wait(), timeout=5)


def test_sse_frames_split_multiline_data():
    assert advisor_service.sse("note", "a\nb") == "event: note\ndata: a\ndata: b\n\n"
