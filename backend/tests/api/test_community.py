import asyncio
import re

import pytest
from sqlalchemy import func, select

from core.community import CATEGORIES
from core.config import get_settings
from core.security import create_token
from core.timeutil import utcnow
from models.audit import AuditLog
from models.community import CommunityReply, CommunityTopic
from tests.conftest import TEST_DB

BASE = "/api/v1/community/topics"
TOPIC = {"title": "How did you first learn Docker?", "body": "Tutorials are not sticking.",
         "category": "DevOps/Cloud"}
MISSING = "00000000-0000-0000-0000-000000000000"
TOPIC_KEYS = {"id", "title", "body", "category", "author", "createdAt", "lastActivityAt", "replyCount"}


@pytest.fixture(autouse=True)
def _generous_limits(monkeypatch):
    for name in ("COMMUNITY_TOPICS_PER_HOUR", "COMMUNITY_REPLIES_PER_5_MINUTES"):
        monkeypatch.setenv(name, "1000")
    get_settings.cache_clear()


async def make_topic(client, headers, **changes):
    r = await client.post(BASE, json=TOPIC | changes, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def reply(client, headers, topic_id, body="Containerise an app you wrote."):
    r = await client.post(f"{BASE}/{topic_id}/replies", json={"body": body}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def titles(client, **params):
    r = await client.get(BASE, params=params)
    assert r.status_code == 200, r.text
    return [t["title"] for t in r.json()["items"]]


async def test_create_reply_and_read_as_visitor(client, student):
    user_id, h = student
    topic = await make_topic(client, h)
    assert set(topic) == TOPIC_KEYS and topic["replyCount"] == 0
    assert topic["createdAt"] == topic["lastActivityAt"] and topic["createdAt"] > 10**12
    assert re.fullmatch(r"member-[0-9a-f]{8}", topic["author"])

    answer = await reply(client, h, topic["id"])
    assert set(answer) == {"id", "topicId", "author", "body", "createdAt"}
    assert answer["topicId"] == topic["id"] and answer["author"] == topic["author"]

    listed = await client.get(BASE)
    detail = await client.get(f"{BASE}/{topic['id']}")
    assert listed.json()["total"] == 1
    assert detail.json()["topic"]["replyCount"] == 1
    assert detail.json()["topic"]["lastActivityAt"] == answer["createdAt"]
    assert detail.json()["replies"] == [answer]
    for text in (listed.text, detail.text):
        assert "student@example.com" not in text and user_id not in text and "author_id" not in text


async def test_empty_list(client):
    assert (await client.get(BASE)).json() == {"items": [], "total": 0}


@pytest.mark.parametrize("path", [BASE, f"{BASE}/{MISSING}/replies"])
async def test_writes_need_a_login(client, student, path):
    body = TOPIC if path == BASE else {"body": "x"}
    r = await client.post(path, json=body)
    assert r.status_code == 401 and r.json()["code"] == "not_authenticated"
    expired, _, _ = create_token(student[0], "student", "access", now=utcnow().replace(year=2020))
    for token in (expired, "garbage"):
        r = await client.post(path, json=body, headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401 and r.json()["code"] == "invalid_token"


async def test_public_reads_ignore_a_bad_token(client):
    assert (await client.get(BASE, headers={"Authorization": "Bearer garbage"})).status_code == 200


async def test_admins_can_post(client, admin):
    await make_topic(client, admin[1])


async def test_every_category_works(client, student):
    for category in CATEGORIES:
        await make_topic(client, student[1], category=category)
        assert (await client.get(BASE, params={"category": category})).json()["total"] == 1


@pytest.mark.parametrize("changes", [
    {"category": "Data & AI"}, {"category": "Networking & Infrastructure"},
    {"title": "  \n\t "}, {"body": "   "}, {"title": "a" * 151}, {"body": "a" * 5001},
    {"title": "nul\x00"}, {"author": "someone-else"}, {"authorId": MISSING}, {"title": None},
])
async def test_invalid_topics(client, student, changes):
    r = await client.post(BASE, json=TOPIC | changes, headers=student[1])
    assert r.status_code == 422 and r.json()["code"] == "validation_error" and r.json()["message"]


async def test_lone_surrogate_is_422_not_500(client, student):
    raw = b'{"title": "bad \\ud800", "body": "b", "category": "Networking"}'
    r = await client.post(BASE, content=raw, headers=student[1] | {"Content-Type": "application/json"})
    assert r.status_code == 422


async def test_exact_lengths_trimming_and_plain_text(client, student):
    h = student[1]
    topic = await make_topic(client, h, title="  " + "t" * 150 + "  ", body="b" * 5000)
    assert len(topic["title"]) == 150 and len(topic["body"]) == 5000
    await reply(client, h, topic["id"], "r" * 3000)
    for bad in ("r" * 3001, " \n "):
        r = await client.post(f"{BASE}/{topic['id']}/replies", json={"body": bad}, headers=h)
        assert r.status_code == 422
    kept = await reply(client, h, topic["id"], "\n<b>one</b> &\n\ntwo\n")
    assert kept["body"] == "<b>one</b> &\n\ntwo"


async def test_search_title_body_author_and_literal_wildcards(client, student, make_user):
    first = await make_topic(client, student[1], title="Python 100% tips", body="alpha")
    _, other = await make_user("other@example.com")
    second = await make_topic(client, other, title="snake_case", body="Beta GAMMA")
    assert await titles(client, q="PYTHON") == [first["title"]]
    assert await titles(client, q="gamma") == [second["title"]]
    assert await titles(client, q=second["author"]) == [second["title"]]
    assert await titles(client, q="%") == [first["title"]]
    assert await titles(client, q="_") == [second["title"]]
    assert await titles(client, q="\\") == []
    assert await titles(client, q="other@example") == []
    assert (await client.get(BASE, params={"q": "a" * 100})).status_code == 200


@pytest.mark.parametrize("params", [
    {"q": "a" * 101}, {"q": "a\x00b"}, {"limit": 0}, {"limit": 101}, {"offset": -1},
    {"offset": 10**30}, {"sort": "oldest"}, {"category": "nope"},
])
async def test_invalid_queries(client, params):
    r = await client.get(BASE, params=params)
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


async def test_sorts(client, student):
    h = student[1]
    a, b, c, _d = [await make_topic(client, h, title=t) for t in "abcd"]
    for target in (a, a, b, c):
        await asyncio.sleep(0.003)
        await reply(client, h, target["id"])
    assert await titles(client) == ["c", "b", "a", "d"]
    assert await titles(client, sort="popular") == ["a", "c", "b", "d"]
    await asyncio.sleep(0.003)
    await make_topic(client, h, title="e")
    assert await titles(client, sort="unanswered") == ["e", "d"]
    r = await client.get(BASE, params={"sort": "unanswered", "limit": 1, "offset": 1})
    assert r.json()["total"] == 2 and [t["title"] for t in r.json()["items"]] == ["d"]


async def test_load_more_limits(client, student):
    for i in range(35):
        await make_topic(client, student[1], title=f"topic {i}")
    r = await client.get(BASE, params={"limit": 30})
    assert r.status_code == 200 and len(r.json()["items"]) == 30 and r.json()["total"] == 35
    assert (await client.get(BASE, params={"limit": 100})).status_code == 200


@pytest.mark.parametrize("topic_id", [MISSING, "abc", "123", "%00"])
async def test_missing_and_malformed_ids_are_404(client, student, session_factory, topic_id):
    for r in (await client.get(f"{BASE}/{topic_id}"),
              await client.post(f"{BASE}/{topic_id}/replies", json={"body": "x"}, headers=student[1])):
        assert r.status_code == 404 and r.json()["code"] == "not_found"
    async with session_factory() as s:
        assert await s.scalar(select(func.count()).select_from(CommunityReply)) == 0


async def test_replies_oldest_first_and_not_paginated(client, student):
    topic = await make_topic(client, student[1])
    for i in range(25):
        await reply(client, student[1], topic["id"], f"reply {i}")
    got = (await client.get(f"{BASE}/{topic['id']}")).json()
    assert [r["createdAt"] for r in got["replies"]] == sorted(r["createdAt"] for r in got["replies"])
    assert len(got["replies"]) == 25 == got["topic"]["replyCount"]


async def test_failed_reply_changes_nothing(client, student, session_factory, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession

    topic = await make_topic(client, student[1])

    async def boom(self):
        await self.flush()
        raise RuntimeError("commit failed")

    monkeypatch.setattr(AsyncSession, "commit", boom)
    with pytest.raises(RuntimeError):
        await client.post(f"{BASE}/{topic['id']}/replies", json={"body": "x"}, headers=student[1])
    monkeypatch.undo()
    got = (await client.get(f"{BASE}/{topic['id']}")).json()
    assert got["replies"] == [] and got["topic"] == topic


@pytest.mark.skipif(TEST_DB.startswith("sqlite"), reason="needs real concurrent transactions")
async def test_simultaneous_replies_and_removals(client, student, admin):
    topic = await make_topic(client, student[1])
    made = await asyncio.gather(*[reply(client, student[1], topic["id"]) for _ in range(30)])
    got = (await client.get(f"{BASE}/{topic['id']}")).json()
    assert got["topic"]["replyCount"] == 30 == len(got["replies"])
    assert got["topic"]["lastActivityAt"] == max(r["createdAt"] for r in made)

    removals = [client.delete(f"/api/v1/admin/community/replies/{r['id']}", headers=admin[1])
                for r in made[:10] for _ in range(2)]  # every reply is removed twice at once
    results = await asyncio.gather(*removals, *[reply(client, student[1], topic["id"]) for _ in range(10)])
    codes = [r.status_code for r in results[:20]]
    assert codes.count(204) == 10 and codes.count(404) == 10
    got = (await client.get(f"{BASE}/{topic['id']}")).json()
    assert got["topic"]["replyCount"] == 30 == len(got["replies"])
    assert got["topic"]["lastActivityAt"] == max(r["createdAt"] for r in got["replies"])


async def test_deleted_account_keeps_posts_without_author(client, student, admin, session_factory):
    topic = await make_topic(client, admin[1])
    mine = await make_topic(client, student[1], title="mine")
    await reply(client, student[1], topic["id"])
    assert (await client.delete("/api/v1/me", headers=student[1])).status_code == 204
    assert (await client.get(f"{BASE}/{mine['id']}")).json()["topic"]["author"] == "Deleted user"
    assert (await client.get(f"{BASE}/{topic['id']}")).json()["replies"][0]["author"] == "Deleted user"
    assert await titles(client, q="deleted user") == ["mine"]
    async with session_factory() as s:
        assert (await s.get(CommunityTopic, mine["id"])).author_id is None


@pytest.mark.parametrize("kind", ["topics", "replies"])
async def test_only_admins_can_remove(client, student, kind):
    path = f"/api/v1/admin/community/{kind}/{MISSING}"
    assert (await client.delete(path)).status_code == 401
    assert (await client.delete(path, headers=student[1])).status_code == 403


async def test_moderation_keeps_counters_and_audits(client, student, admin, session_factory):
    h, ah = student[1], admin[1]
    topic = await make_topic(client, h)
    first = await reply(client, h, topic["id"], "first")
    await asyncio.sleep(0.003)
    second = await reply(client, h, topic["id"], "second")

    async def state():
        return (await client.get(f"{BASE}/{topic['id']}")).json()["topic"]

    url = "/api/v1/admin/community/replies/"
    assert (await client.delete(url + second["id"], headers=ah)).status_code == 204
    assert (await state())["replyCount"] == 1
    assert (await state())["lastActivityAt"] == first["createdAt"]
    assert (await client.delete(url + first["id"], headers=ah)).status_code == 204
    assert (await state())["replyCount"] == 0
    assert (await state())["lastActivityAt"] == topic["createdAt"]
    assert (await client.delete(url + first["id"], headers=ah)).status_code == 404

    await reply(client, h, topic["id"])
    url = f"/api/v1/admin/community/topics/{topic['id']}"
    assert (await client.delete(url, headers=ah)).status_code == 204
    assert (await client.delete(url, headers=ah)).status_code == 404
    assert (await client.get(f"{BASE}/{topic['id']}")).status_code == 404
    async with session_factory() as s:
        assert await s.scalar(select(func.count()).select_from(CommunityReply)) == 0
        rows = (await s.execute(select(AuditLog).order_by(AuditLog.id))).scalars().all()
    assert [r.action for r in rows] == ["community.reply.delete"] * 2 + ["community.topic.delete"]
    assert all(r.user_id == admin[0] for r in rows)


def limited(response):
    assert response.status_code == 429 and response.json()["code"] == "rate_limited"
    assert int(response.headers["Retry-After"]) >= 1


async def test_write_rate_limits(client, student, monkeypatch):
    monkeypatch.setenv("COMMUNITY_TOPICS_PER_HOUR", "1")
    monkeypatch.setenv("COMMUNITY_REPLIES_PER_5_MINUTES", "1")
    get_settings.cache_clear()
    topic = await make_topic(client, student[1])
    limited(await client.post(BASE, json=TOPIC, headers=student[1]))
    await reply(client, student[1], topic["id"])
    limited(await client.post(f"{BASE}/{topic['id']}/replies", json={"body": "x"}, headers=student[1]))


async def test_read_limit_ignores_forwarded_header_from_untrusted_peer(client, monkeypatch):
    monkeypatch.setenv("COMMUNITY_READS_PER_MINUTE_IP", "1")
    get_settings.cache_clear()
    assert (await client.get(BASE, headers={"X-Forwarded-For": "1.1.1.1"})).status_code == 200
    limited(await client.get(BASE, headers={"X-Forwarded-For": "2.2.2.2"}))


async def test_read_limit_is_per_client_behind_trusted_proxy(client, monkeypatch):
    monkeypatch.setenv("COMMUNITY_READS_PER_MINUTE_IP", "1")
    monkeypatch.setenv("TRUSTED_PROXIES", "127.0.0.0/8")
    get_settings.cache_clear()
    assert (await client.get(BASE, headers={"X-Forwarded-For": "1.1.1.1"})).status_code == 200
    assert (await client.get(BASE, headers={"X-Forwarded-For": "2.2.2.2"})).status_code == 200
    # a made-up left-hand entry does not give the caller a fresh bucket
    limited(await client.get(BASE, headers={"X-Forwarded-For": "9.9.9.9, 1.1.1.1"}))


async def test_search_has_its_own_limit(client, monkeypatch):
    monkeypatch.setenv("COMMUNITY_SEARCHES_PER_MINUTE_IP", "1")
    get_settings.cache_clear()
    assert (await client.get(BASE, params={"q": "a"})).status_code == 200
    limited(await client.get(BASE, params={"q": "b"}))
    assert (await client.get(BASE)).status_code == 200
