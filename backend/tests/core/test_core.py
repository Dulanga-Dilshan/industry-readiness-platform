import pytest
from pydantic import ValidationError

from core import clusters
from core.config import Settings
from core.exceptions import UnauthorizedError
from core.security import create_token, decode_token, hash_password, secrets_match, verify_password
from core.skills import canonical_skill


def test_secrets_match():
    assert secrets_match("abc", "abc")
    assert not secrets_match("abd", "abc")
    assert not secrets_match(None, "abc")
    assert not secrets_match("", "")


def test_cors_origins_parsed_from_env_string():
    assert Settings(cors_origins="http://a.test, http://b.test").cors_origins == ["http://a.test", "http://b.test"]


def test_production_rejects_default_secrets():
    with pytest.raises(ValidationError, match="default secrets"):
        Settings(env="production")


def test_production_accepts_real_secrets():
    s = Settings(env="production", advisor_service_secret="x" * 32, advisor_admin_key="y" * 32,
                 jwt_secret="z" * 32, admin_password="p" * 16, minio_secret_key="m" * 32)
    assert s.env == "production"


def test_password_hash_roundtrip():
    h = hash_password("correct-horse")
    assert verify_password("correct-horse", h)
    assert not verify_password("wrong", h)
    assert not verify_password("anything", None)  # unknown user path


def test_token_types_are_not_interchangeable():
    access, _, _ = create_token("u1", "student", "access")
    refresh, _, _ = create_token("u1", "student", "refresh")
    assert decode_token(access, "access")["sub"] == "u1"
    with pytest.raises(UnauthorizedError):
        decode_token(access, "refresh")
    with pytest.raises(UnauthorizedError):
        decode_token(refresh, "access")
    with pytest.raises(UnauthorizedError):
        decode_token(access + "x", "access")


@pytest.mark.parametrize("spelling", ["DevOps/Cloud", "DevOps / Cloud Engineering", "devops_cloud", "DEVOPS/CLOUD"])
def test_cluster_spellings(spelling):
    assert clusters.to_slug(spelling) == "devops_cloud"


def test_cluster_names_and_unknown():
    assert clusters.to_name("data_ai") == "Data & AI"
    assert clusters.to_name("other") == "Other"
    assert clusters.to_slug("Basket Weaving") is None
    assert set(clusters.NAMES) == {"Software Engineering", "DevOps/Cloud", "Cybersecurity",
                                   "Networking & Infrastructure", "Data & AI"}


def test_canonical_skill_is_case_insensitive():
    assert canonical_skill("python") == "Python"
    assert canonical_skill("not-a-skill-xyz") is None


def test_production_rejects_short_jwt_secret():
    with pytest.raises(ValidationError, match="32 characters"):
        Settings(env="production", advisor_service_secret="x" * 32, advisor_admin_key="y" * 32,
                 jwt_secret="short-but-not-default", admin_password="p" * 16, minio_secret_key="m" * 32)
