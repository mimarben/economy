"""PAT scope enforcement and brain read-endpoint access.

These tests exercise the real FastAPI app with a shared SQLite connection
(StaticPool) so the dependency overrides work across TestClient threads.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from models import Base, User, UserRoleEnum
from models.auth.api_token import ApiToken
from services.auth.api_token_crypto import generate_token
from services.core.security_service import hash_password

_PASSWORD = "StrongPass1!"


@pytest.fixture
def pat_env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("API_TOKEN_PEPPER", "test-pepper")


@pytest.fixture
def env(pat_env):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    user = User(
        name="Ada",
        surname1="Lovelace",
        dni="11111111H",
        email="ada@example.com",
        active=True,
        password=hash_password(_PASSWORD),
        role=UserRoleEnum.USER,
    )
    db.add(user)
    db.commit()

    from app import create_app
    from config import TestingConfig
    from db.database import get_db

    application = create_app(TestingConfig)
    application.dependency_overrides[get_db] = lambda: db
    client = TestClient(application)

    try:
        yield {"client": client, "db": db, "user": user}
    finally:
        application.dependency_overrides.clear()
        db.close()
        engine.dispose()


def _make_token(db, user, scopes: list[str]) -> str:
    raw, prefix, token_hash = generate_token()
    db.add(ApiToken(
        user_id=user.id,
        name="test-token",
        prefix=prefix,
        token_hash=token_hash,
        scopes=scopes,
    ))
    db.commit()
    return raw


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_read_pat_can_access_brain_endpoints(env, monkeypatch):
    """The endpoints used by /mnt/SRC/00-Inversiones/fetch_snapshot.py."""
    from services.investments.market_quote_service import MarketQuoteService

    monkeypatch.setattr(
        MarketQuoteService,
        "get_quotes",
        lambda self, isins, force_refresh=False: [],
    )
    token = _make_token(env["db"], env["user"], ["read"])
    headers = _headers(token)
    client = env["client"]

    for path in (
        "/api/summary/wealth",
        "/api/summary/wealth-analysis",
        "/api/positions",
        "/api/market/quotes?isins=TEST",
        "/api/analysis/ping",
    ):
        response = client.get(path, headers=headers)
        assert response.status_code == 200, f"{path}: {response.text}"

    ping = client.get("/api/analysis/ping", headers=headers).json()
    assert ping["response"]["scopes"] == ["read"]
    assert ping["response"]["user_id"] == env["user"].id


def test_read_pat_cannot_write(env):
    token = _make_token(env["db"], env["user"], ["read"])
    client = env["client"]

    response = client.post("/api/savings/process-matured", headers=_headers(token))
    assert response.status_code == 403
    assert response.json()["detail"] == "AUTH_INSUFFICIENT_SCOPE"

    response = client.delete("/api/expenses/999", headers=_headers(token))
    assert response.status_code == 403
    assert response.json()["detail"] == "AUTH_INSUFFICIENT_SCOPE"


def test_write_pat_can_write(env):
    token = _make_token(env["db"], env["user"], ["read", "write"])
    client = env["client"]

    response = client.post("/api/savings/process-matured", headers=_headers(token))
    assert response.status_code == 200


def test_write_only_pat_cannot_read(env):
    token = _make_token(env["db"], env["user"], ["write"])
    client = env["client"]

    response = client.get("/api/banks", headers=_headers(token))
    assert response.status_code == 403
    assert response.json()["detail"] == "AUTH_INSUFFICIENT_SCOPE"


def test_empty_scope_pat_fails_closed(env):
    token = _make_token(env["db"], env["user"], [])
    client = env["client"]

    response = client.get("/api/banks", headers=_headers(token))
    assert response.status_code == 403
    assert response.json()["detail"] == "AUTH_INSUFFICIENT_SCOPE"


def test_snapshot_endpoint_admin_pat_gets_all_owners(env):
    env["user"].role = UserRoleEnum.ADMIN
    env["db"].commit()
    token = _make_token(env["db"], env["user"], ["read"])
    response = env["client"].get(
        "/api/analysis/snapshot",
        headers=_headers(token),
    )
    assert response.status_code == 200
    body = response.json()["response"]
    assert body["scope"] == "all"
    assert body["owner_user_id"] == env["user"].id
    assert "wealth_summary" in body
    assert "wealth_analysis" in body
    assert "positions" in body


def test_snapshot_endpoint_non_admin_pat_gets_own_scope(env):
    token = _make_token(env["db"], env["user"], ["read"])
    response = env["client"].get(
        "/api/analysis/snapshot",
        headers=_headers(token),
    )
    assert response.status_code == 200
    assert response.json()["response"]["scope"] == "own"


def test_snapshot_endpoint_requires_read_scope(env):
    token = _make_token(env["db"], env["user"], ["write"])
    response = env["client"].get(
        "/api/analysis/snapshot",
        headers=_headers(token),
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "AUTH_INSUFFICIENT_SCOPE"


def test_router_level_scope_applies_to_global_meta_endpoint(env):
    """A protected router with no handler-level user dependency is covered too."""
    token = _make_token(env["db"], env["user"], ["write"])
    response = env["client"].get("/api/meta/card", headers=_headers(token))
    assert response.status_code == 403
    assert response.json()["detail"] == "AUTH_INSUFFICIENT_SCOPE"


def test_pat_cannot_manage_tokens_or_change_password(env):
    token = _make_token(env["db"], env["user"], ["read", "write"])
    headers = _headers(token)
    client = env["client"]

    assert client.get("/api/me/tokens", headers=headers).status_code == 403
    assert client.post(
        "/api/me/tokens",
        headers=headers,
        json={"name": "escalate", "scopes": ["read", "write"]},
    ).status_code == 403
    assert client.delete("/api/me/tokens/1", headers=headers).status_code == 403
    assert client.post(
        "/api/auth/change-password",
        headers=headers,
        json={"current_password": _PASSWORD, "new_password": "StrongPass2!"},
    ).status_code == 403

    for response in (
        client.get("/api/me/tokens", headers=headers),
        client.post(
            "/api/me/tokens",
            headers=headers,
            json={"name": "escalate", "scopes": ["read", "write"]},
        ),
        client.post(
            "/api/auth/change-password",
            headers=headers,
            json={"current_password": _PASSWORD, "new_password": "StrongPass2!"},
        ),
    ):
        assert response.json()["detail"] == "AUTH_JWT_REQUIRED"


def test_pat_cannot_use_admin_only_endpoints(env):
    token = _make_token(env["db"], env["user"], ["read", "write"])
    response = env["client"].get("/api/users", headers=_headers(token))
    assert response.status_code == 403
    assert response.json()["detail"] == "AUTH_FORBIDDEN"


def test_jwt_still_reads_without_pat_scopes(env):
    client = env["client"]
    login = client.post(
        "/api/auth/login",
        json={"email": "ada@example.com", "password": _PASSWORD},
    )
    assert login.status_code == 200
    jwt = login.json()["response"]["access_token"]

    response = client.get("/api/banks", headers=_headers(jwt))
    assert response.status_code == 200
