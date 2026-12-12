import pytest

from tests.conftest import SERVICE_HEADERS


async def register(client, email="new@example.com", password="long-enough-pw"):
    return await client.post("/api/v1/auth/register", json={"email": email, "password": password})


async def login(client, email="new@example.com", password="long-enough-pw"):
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


async def test_register_login_me(client):
    r = await register(client, "Mixed.Case@Example.com")
    assert r.status_code == 201 and r.json()["email"] == "mixed.case@example.com"
    assert r.json()["role"] == "student" and "password" not in r.text and "password_hash" not in r.text
    tokens = (await login(client, "mixed.case@example.com")).json()
    me = await client.get("/api/v1/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "mixed.case@example.com"


@pytest.mark.parametrize(("academic", "program", "semester"), [
    ({"university": "vavuniya", "faculty": "technological_studies", "current_semester": "4.2"}, "UOV-BICT-HONS", "4.2"),
    ({"university": "vavuniya", "faculty": "applied_science"}, "", ""),
    ({"university": "other", "university_name": "Another University"}, "", ""),
    ({"university": "not_enrolled"}, "", ""),
])
async def test_registration_saves_study_details_and_sends_advisor_context(client, advisor, academic, program, semester):
    response = await client.post("/api/v1/auth/register", json={
        "email": "new@example.com", "password": "long-enough-pw", "target_cluster": "Data & AI", **academic,
    })
    assert response.status_code == 201
    token = (await login(client)).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    profile = (await client.get("/api/v1/me/profile", headers=headers)).json()
    assert all(profile[key] == value for key, value in academic.items())
    assert (await client.post("/api/v1/advisor/ask", headers=headers, json={"question": "What should I study?"})).status_code == 200
    request_profile = advisor.fake.asks[-1].profile
    assert (request_profile.program_id, request_profile.current_semester, request_profile.target_cluster) == (
        program, semester, "Data & AI")


@pytest.mark.parametrize("academic", [
    {"university": "vavuniya"}, {"university": "other", "university_name": " "},
    {"university": "vavuniya", "faculty": "technological_studies", "current_semester": "5.1"},
    {"university": "other", "university_name": "Another University", "faculty": "technological_studies",
     "current_semester": "2.1"},
])
async def test_registration_rejects_invalid_academic_combinations(client, academic):
    response = await client.post("/api/v1/auth/register", json={
        "email": "new@example.com", "password": "long-enough-pw", **academic,
    })
    assert response.status_code == 422


async def test_cannot_register_as_admin(client):
    r = await client.post("/api/v1/auth/register",
                          json={"email": "x@example.com", "password": "long-enough-pw", "role": "admin"})
    assert r.status_code == 201 and r.json()["role"] == "student"


async def test_duplicate_and_weak_password(client):
    await register(client)
    dup = await register(client)
    assert dup.status_code == 409 and dup.json()["code"] == "email_taken"
    weak = await register(client, "other@example.com", "short")
    assert weak.status_code == 422 and weak.json()["code"] == "validation_error"


async def test_wrong_password_and_unknown_email_look_the_same(client):
    await register(client)
    a = await login(client, password="wrong-password")
    b = await login(client, "nobody@example.com", "whatever-pw")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


async def test_swagger_token_form_login(client):
    await register(client)
    r = await client.post("/api/v1/auth/token", data={"username": "new@example.com", "password": "long-enough-pw"})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"


async def test_refresh_rotates_and_old_token_is_dead(client):
    await register(client)
    first = (await login(client)).json()
    second = await client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert second.status_code == 200
    reuse = await client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert reuse.status_code == 401
    again = await client.post("/api/v1/auth/refresh", json={"refresh_token": second.json()["refresh_token"]})
    assert again.status_code == 200


async def test_access_token_cannot_be_used_as_refresh(client):
    await register(client)
    tokens = (await login(client)).json()
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert r.status_code == 401


async def test_logout_revokes_refresh_token(client):
    await register(client)
    tokens = (await login(client)).json()
    assert (await client.post("/api/v1/auth/logout", json={"refresh_token": tokens["refresh_token"]})).status_code == 204
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401


async def test_no_token_and_garbage_token(client):
    assert (await client.get("/api/v1/me")).status_code == 401
    bad = await client.get("/api/v1/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert bad.status_code == 401 and bad.json()["code"] == "invalid_token"


async def test_service_secret_never_opens_user_routes(client):
    for path in ("/api/v1/me", "/api/v1/me/profile", "/api/v1/admin/settings"):
        r = await client.get(path, headers=SERVICE_HEADERS)
        assert r.status_code == 401, path


async def test_deactivated_user_is_locked_out_immediately(client, student, session_factory):
    from models.user import User

    user_id, headers = student
    async with session_factory() as s:
        (await s.get(User, user_id)).is_active = False
        await s.commit()
    assert (await client.get("/api/v1/me", headers=headers)).status_code == 401


async def test_login_is_rate_limited_per_email(client):
    await register(client)
    codes = [(await login(client, password="wrong-password")).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


async def test_seed_admin_creates_once(session_factory):
    from sqlalchemy import select

    from models.user import User
    from services.auth_service import seed_admin

    await seed_admin(session_factory)
    await seed_admin(session_factory)
    async with session_factory() as s:
        admins = (await s.execute(select(User).where(User.role == "admin"))).scalars().all()
    assert len(admins) == 1
