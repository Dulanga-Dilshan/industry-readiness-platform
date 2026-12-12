import pytest

PROFILE = {"university": "vavuniya", "faculty": "technological_studies",
           "current_semester": "3.1", "target_cluster": "Data & AI", "self_assessed_skills": ["Python", "python"],
           "goals": ["get an internship"], "constraints": ["no weekends"]}


async def test_empty_profile_then_save(client, student):
    _, h = student
    assert (await client.get("/api/v1/me/profile", headers=h)).json()["current_semester"] is None
    r = await client.put("/api/v1/me/profile", json=PROFILE, headers=h)
    assert r.status_code == 200
    assert r.json()["self_assessed_skills"] == ["Python"]  # de-duplicated, case-insensitive
    assert (await client.get("/api/v1/me/profile", headers=h)).json()["target_cluster"] == "Data & AI"


async def test_cluster_spellings_are_normalised(client, student):
    _, h = student
    r = await client.put("/api/v1/me/profile", json={"target_cluster": "DevOps / Cloud Engineering"}, headers=h)
    assert r.json()["target_cluster"] == "DevOps/Cloud"


@pytest.mark.parametrize("body", [{"current_semester": "third"}, {"current_semester": "3.10"},
                                  {"target_cluster": "Basket Weaving"}, {"goals": [f"goal {i}" for i in range(11)]}])
async def test_invalid_profiles_are_rejected(client, student, body):
    _, h = student
    assert (await client.put("/api/v1/me/profile", json=body, headers=h)).status_code == 422


async def test_profile_is_pushed_to_advisor_without_memory_consent(client, student, advisor):
    user_id, h = student
    await client.put("/api/v1/me/profile", json=PROFILE, headers=h)
    sent = advisor.fake.profiles[-1]
    assert sent.user_id == user_id and sent.current_semester == "3.1" and sent.target_cluster == "Data & AI"
    assert sent.program_id == "UOV-BICT-HONS"
    assert dict(sent.consent) == {"store_memory": False}


async def test_profile_saves_even_when_advisor_is_down(client, student, advisor):
    _, h = student
    advisor.fake.fail_profile = True
    r = await client.put("/api/v1/me/profile", json=PROFILE, headers=h)
    assert r.status_code == 200
    assert (await client.get("/api/v1/me/profile", headers=h)).json()["current_semester"] == "3.1"


async def test_users_only_see_their_own_profile(client, student, make_user):
    _, h1 = student
    await client.put("/api/v1/me/profile", json=PROFILE, headers=h1)
    _, h2 = await make_user("other@example.com")
    assert (await client.get("/api/v1/me/profile", headers=h2)).json()["current_semester"] is None


async def test_delete_account_removes_everything(client, student, advisor, redis, session_factory):
    from models.user import User, UserProfile

    user_id, h = student
    await client.put("/api/v1/me/profile", json=PROFILE, headers=h)
    await redis.set(f"chat:{user_id}:s1", "[]")
    assert (await client.delete("/api/v1/me", headers=h)).status_code == 204
    async with session_factory() as s:
        assert await s.get(User, user_id) is None and await s.get(UserProfile, user_id) is None
    assert advisor.fake.deleted == [user_id]
    assert await redis.get(f"chat:{user_id}:s1") is None
    assert (await client.get("/api/v1/me", headers=h)).status_code == 401  # token dies with the account


async def test_delete_account_queues_retry_when_advisor_down(client, app, student, monkeypatch):
    from services.grpc.advisor_client import AdvisorClient

    app.state.advisor = AdvisorClient("127.0.0.1:1", "s", "a")  # nothing listens here
    queued = []
    import workers.tasks.advisor as task

    monkeypatch.setattr(task.delete_user, "delay", lambda uid: queued.append(uid))
    user_id, h = student
    r = await client.delete("/api/v1/me", headers=h)
    assert r.status_code == 204
    assert queued == [user_id]
