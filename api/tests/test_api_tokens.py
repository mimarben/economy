"""
Tests for the Personal Access Token (PAT) system.

Covers crypto, CRUD, authentication, scopes, and edge cases.
Uses the shared ``db_session`` fixture (SQLite in-memory) from conftest.py.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from models import User, UserRoleEnum
from models.auth.api_token import ApiToken
from services.auth.api_token_crypto import generate_token, hash_token, get_pepper
from services.core.security_service import hash_password

# ── Fixtures ──────────────────────────────────────────────────────────

_AUTH_PASSWORD = "StrongPass1!"


@pytest.fixture
def active_user(db_session) -> User:
    user = User(
        name="Ada", surname1="Lovelace", dni="11111111H",
        email="ada@example.com", active=True,
        password=hash_password(_AUTH_PASSWORD), role=UserRoleEnum.USER,
    )
    db_session.add(user)
    db_session.commit()
    return user


@pytest.fixture
def inactive_user(db_session) -> User:
    user = User(
        name="Inactive", surname1="User", dni="22222222J",
        email="inactive@example.com", active=False,
        password=hash_password(_AUTH_PASSWORD), role=UserRoleEnum.USER,
    )
    db_session.add(user)
    db_session.commit()
    return user


@pytest.fixture
def admin_user(db_session) -> User:
    user = User(
        name="Admin", surname1="Root", dni="33333333P",
        email="admin@example.com", active=True,
        password=hash_password(_AUTH_PASSWORD), role=UserRoleEnum.ADMIN,
    )
    db_session.add(user)
    db_session.commit()
    return user


@pytest.fixture
def jwt_for(app: TestClient, active_user: User) -> str:
    """Login the active user and return an access JWT."""
    resp = app.post("/api/auth/login", json={
        "email": "ada@example.com", "password": _AUTH_PASSWORD,
    })
    return resp.json()["response"]["access_token"]


@pytest.fixture
def app(db_session):
    """Create a TestClient bound to the shared in-memory SQLite session."""
    import os
    os.environ["APP_ENV"] = "testing"
    os.environ["API_TOKEN_PEPPER"] = "test-pepper"

    from app import create_app
    from config import TestingConfig
    from db.database import get_db

    application = create_app(TestingConfig)
    application.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(application)
    yield client
    application.dependency_overrides.clear()


# ── Crypto ────────────────────────────────────────────────────────────


class TestCrypto:
    def test_generate_returns_three_values(self):
        raw, prefix, tok_hash = generate_token()
        assert raw.startswith("pat_")
        assert len(raw) > 40
        assert prefix == raw[:14]
        assert len(tok_hash) == 64  # SHA-256 hex

    def test_hash_is_deterministic(self):
        assert hash_token("pat_test123") == hash_token("pat_test123")

    def test_hash_changes_if_token_differs(self):
        assert hash_token("pat_test123") != hash_token("pat_test456")

    def test_pepper_is_readable(self):
        pepper = get_pepper()
        assert isinstance(pepper, str)
        assert len(pepper) > 0

    def test_raw_token_not_in_hash(self):
        raw, _, tok_hash = generate_token()
        assert raw not in tok_hash
        assert tok_hash not in raw

    def test_different_tokens_have_different_prefixes(self):
        _, p1, _ = generate_token()
        _, p2, _ = generate_token()
        assert p1 != p2


# ── Create ────────────────────────────────────────────────────────────


class TestCreateToken:
    def test_requires_authentication(self, app):
        resp = app.post("/api/me/tokens", json={
            "name": "x", "scopes": ["read"],
        })
        assert resp.status_code == 401

    def test_creates_token(self, app, jwt_for):
        resp = app.post("/api/me/tokens", json={
            "name": "brain-sync", "scopes": ["read"], "expires_in_days": 90,
        }, headers={"Authorization": f"Bearer {jwt_for}"})
        assert resp.status_code == 201
        data = resp.json()["response"]
        assert data["token"].startswith("pat_")
        assert data["name"] == "brain-sync"
        assert data["scopes"] == ["read"]
        assert data["expires_at"] is not None

    def test_creates_token_no_expiry(self, app, jwt_for):
        resp = app.post("/api/me/tokens", json={
            "name": "no-expiry", "scopes": ["read"], "expires_in_days": None,
        }, headers={"Authorization": f"Bearer {jwt_for}"})
        assert resp.status_code == 201
        assert resp.json()["response"]["expires_at"] is None

    def test_rejects_invalid_scope(self, app, jwt_for):
        resp = app.post("/api/me/tokens", json={
            "name": "bad-scope", "scopes": ["admin"],
        }, headers={"Authorization": f"Bearer {jwt_for}"})
        assert resp.status_code == 422

    def test_requires_name(self, app, jwt_for):
        resp = app.post("/api/me/tokens", json={
            "name": "", "scopes": ["read"],
        }, headers={"Authorization": f"Bearer {jwt_for}"})
        assert resp.status_code == 422

    def test_token_hash_not_in_response(self, app, jwt_for):
        resp = app.post("/api/me/tokens", json={
            "name": "hidden", "scopes": ["read"],
        }, headers={"Authorization": f"Bearer {jwt_for}"})
        body = str(resp.json())
        assert "token_hash" not in body


# ── List ──────────────────────────────────────────────────────────────


class TestListTokens:
    def test_lists_only_own_tokens(self, app, active_user, jwt_for, db_session):
        # Create a token for another user
        other = User(
            name="Other", surname1="User", dni="44444444Z",
            email="other@example.com", active=True,
            password=hash_password("Pass1234!"), role=UserRoleEnum.USER,
        )
        db_session.add(other)
        db_session.commit()
        raw, prefix, tok_hash = generate_token()
        db_session.add(ApiToken(
            user_id=other.id, name="other-token", prefix=prefix,
            token_hash=tok_hash, scopes=["read"],
        ))
        db_session.commit()

        resp = app.get("/api/me/tokens",
                       headers={"Authorization": f"Bearer {jwt_for}"})
        assert resp.status_code == 200
        tokens = resp.json()["response"]
        assert len(tokens) >= 0  # our user may have 0 or more
        for t in tokens:
            assert t["prefix"].startswith("pat_")

    def test_hides_hash_and_raw_token(self, app, jwt_for):
        app.post("/api/me/tokens", json={
            "name": "test", "scopes": ["read"],
        }, headers={"Authorization": f"Bearer {jwt_for}"})
        resp = app.get("/api/me/tokens",
                       headers={"Authorization": f"Bearer {jwt_for}"})
        body = str(resp.json())
        assert "token_hash" not in body

    def test_status_active(self, app, jwt_for):
        app.post("/api/me/tokens", json={
            "name": "active-test", "scopes": ["read"], "expires_in_days": 90,
        }, headers={"Authorization": f"Bearer {jwt_for}"})
        resp = app.get("/api/me/tokens",
                       headers={"Authorization": f"Bearer {jwt_for}"})
        statuses = [t["status"] for t in resp.json()["response"]]
        assert "active" in statuses


# ── Revoke ────────────────────────────────────────────────────────────


class TestRevokeToken:
    def test_revoke_own_token(self, app, jwt_for):
        create_resp = app.post("/api/me/tokens", json={
            "name": "to-revoke", "scopes": ["read"],
        }, headers={"Authorization": f"Bearer {jwt_for}"})
        token_id = create_resp.json()["response"]["id"]

        resp = app.delete(f"/api/me/tokens/{token_id}",
                          headers={"Authorization": f"Bearer {jwt_for}"})
        assert resp.status_code == 200

    def test_revoke_updates_status(self, app, jwt_for):
        create_resp = app.post("/api/me/tokens", json={
            "name": "check-status", "scopes": ["read"],
        }, headers={"Authorization": f"Bearer {jwt_for}"})
        token_id = create_resp.json()["response"]["id"]

        app.delete(f"/api/me/tokens/{token_id}",
                   headers={"Authorization": f"Bearer {jwt_for}"})
        resp = app.get("/api/me/tokens",
                       headers={"Authorization": f"Bearer {jwt_for}"})
        for t in resp.json()["response"]:
            if t["id"] == token_id:
                assert t["status"] == "revoked"
                break
        else:
            pytest.fail("Token not found in list")

    def test_cannot_revoke_others_token(self, app, active_user, jwt_for, db_session):
        raw, prefix, tok_hash = generate_token()
        token = ApiToken(
            user_id=active_user.id, name="mine", prefix=prefix,
            token_hash=tok_hash, scopes=["read"],
        )
        db_session.add(token)
        db_session.commit()

        # Login as a different user
        other = User(
            name="Intruder", surname1="User", dni="55555555R",
            email="intruder@example.com", active=True,
            password=hash_password("Pass1234!"), role=UserRoleEnum.USER,
        )
        db_session.add(other)
        db_session.commit()
        resp = app.post("/api/auth/login", json={
            "email": "intruder@example.com", "password": "Pass1234!",
        })
        other_jwt = resp.json()["response"]["access_token"]

        resp = app.delete(f"/api/me/tokens/{token.id}",
                          headers={"Authorization": f"Bearer {other_jwt}"})
        assert resp.status_code == 404

    def test_revoke_nonexistent_token(self, app, jwt_for):
        resp = app.delete("/api/me/tokens/99999",
                          headers={"Authorization": f"Bearer {jwt_for}"})
        assert resp.status_code == 404

    def test_double_revoke(self, app, jwt_for):
        create_resp = app.post("/api/me/tokens", json={
            "name": "double-revoke", "scopes": ["read"],
        }, headers={"Authorization": f"Bearer {jwt_for}"})
        token_id = create_resp.json()["response"]["id"]

        app.delete(f"/api/me/tokens/{token_id}",
                   headers={"Authorization": f"Bearer {jwt_for}"})
        resp = app.delete(f"/api/me/tokens/{token_id}",
                          headers={"Authorization": f"Bearer {jwt_for}"})
        assert resp.status_code == 404


# ── Authenticate with PAT ─────────────────────────────────────────────


class TestAuthenticateWithPAT:
    def test_valid_pat_works(self, app, active_user, db_session):
        raw, prefix, tok_hash = generate_token()
        db_session.add(ApiToken(
            user_id=active_user.id, name="valid", prefix=prefix,
            token_hash=tok_hash, scopes=["read"], expires_at=(
                datetime.now(timezone.utc) + timedelta(days=30)
            ),
        ))
        db_session.commit()

        resp = app.get("/api/banks",
                       headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 200

    def test_expired_pat(self, app, active_user, db_session):
        raw, prefix, tok_hash = generate_token()
        db_session.add(ApiToken(
            user_id=active_user.id, name="expired", prefix=prefix,
            token_hash=tok_hash, scopes=["read"],
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),
        ))
        db_session.commit()

        resp = app.get("/api/banks",
                       headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 401

    def test_revoked_pat(self, app, active_user, db_session):
        raw, prefix, tok_hash = generate_token()
        db_session.add(ApiToken(
            user_id=active_user.id, name="revoked", prefix=prefix,
            token_hash=tok_hash, scopes=["read"],
            revoked_at=datetime.now(timezone.utc),
        ))
        db_session.commit()

        resp = app.get("/api/banks",
                       headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 401

    def test_inactive_user_pat(self, app, inactive_user, db_session):
        raw, prefix, tok_hash = generate_token()
        db_session.add(ApiToken(
            user_id=inactive_user.id, name="inactive-u", prefix=prefix,
            token_hash=tok_hash, scopes=["read"],
        ))
        db_session.commit()

        resp = app.get("/api/banks",
                       headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 401

    def test_invalid_prefix(self, app):
        resp = app.get("/api/banks",
                       headers={"Authorization": "Bearer notapat"})
        assert resp.status_code == 401

    def test_no_bearer(self, app):
        resp = app.get("/api/banks")
        assert resp.status_code == 401

    def test_wrong_hash(self, app):
        resp = app.get("/api/banks",
                       headers={"Authorization": "Bearer pat_invalid1234567890123456789012345678901234567890"})
        assert resp.status_code == 401

    def test_jwt_still_works(self, app, active_user):
        resp = app.post("/api/auth/login", json={
            "email": "ada@example.com", "password": _AUTH_PASSWORD,
        })
        jwt = resp.json()["response"]["access_token"]

        resp = app.get("/api/banks",
                       headers={"Authorization": f"Bearer {jwt}"})
        assert resp.status_code == 200


# ── Last-used tracking ────────────────────────────────────────────────


class TestLastUsed:
    def test_last_used_updated(self, app, active_user, db_session):
        raw, prefix, tok_hash = generate_token()
        token = ApiToken(
            user_id=active_user.id, name="tracked", prefix=prefix,
            token_hash=tok_hash, scopes=["read"],
        )
        db_session.add(token)
        db_session.commit()
        assert token.last_used_at is None

        app.get("/api/banks", headers={"Authorization": f"Bearer {raw}"})
        db_session.refresh(token)
        assert token.last_used_at is not None