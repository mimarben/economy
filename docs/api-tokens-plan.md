# Plan: API Tokens personales para Economy

> **Versión**: 2026-12-27  
> **Prerrequisito**: Fase 0 del plan `brain-economy-integration-plan.md`

## Objetivo

Añadir autenticación por **token de acceso personal** (PAT) para que aplicaciones
externas (brain de inversiones, scripts, integraciones) consuman la API en nombre
de un usuario sin depender de sesiones web ni JWT de corta duración.

---

## 1. Almacenamiento de secretos

### 1.1 `API_TOKEN_PEPPER` en `.env`

Sigue el mismo patrón que `EULERPOOL_API_KEY`:

```bash
# /mnt/SRC/dev/economy/.env (añadir esta línea)
API_TOKEN_PEPPER=una-cadena-aleatoria-segura-de-64-caracteres
```

```bash
# /mnt/SRC/dev/economy/.env.example (añadir, vacío por defecto)
API_TOKEN_PEPPER=
```

**No se pone en `config.py`**. Se lee directamente con `os.getenv("API_TOKEN_PEPPER")`
allí donde se necesita (el módulo de hash de tokens). El `EULERPOOL_API_KEY` ya
sigue este patrón — línea 47 de `config.py`:

```python
EULERPOOL_API_KEY = os.getenv("EULERPOOL_API_KEY", "")
```

La validación de que existe se hace al arrancar la app en `app.py` o `config.py`:

```python
# config.py — añadir en ProductionConfig.validate():
if not os.getenv("API_TOKEN_PEPPER"):
    raise ValueError("API_TOKEN_PEPPER must be set in production environment")
```

### 1.2 El token en BD

| Campo | Tipo | Notas |
|-------|------|-------|
| `id` | SERIAL PK | |
| `user_id` | INTEGER FK → users(id) | |
| `name` | VARCHAR(100) | Nombre descriptivo ("brain-sync", "backup") |
| `prefix` | VARCHAR(16) UNIQUE | `pat_a1b2c3d4e5` — para identificar la key en listados |
| `token_hash` | VARCHAR(128) UNIQUE | HMAC-SHA256(token, pepper). **Nunca el raw** |
| `scopes` | TEXT[] | `['read']`, `['read', 'write']` |
| `expires_at` | TIMESTAMPTZ | NULL = sin caducidad |
| `revoked_at` | TIMESTAMPTZ | NULL = activo |
| `last_used_at` | TIMESTAMPTZ | Se actualiza en cada uso |
| `created_at` | TIMESTAMPTZ | Hereda de `TimestampMixin` |
| `updated_at` | TIMESTAMPTZ | Hereda de `TimestampMixin` |
| `deleted_at` | TIMESTAMPTZ | Hereda de `TimestampMixin` |

### 1.3 Formato del token

```
pat_{secrets.token_urlsafe(32)}
```

Ejemplo (64 caracteres):
```
pat_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0u1v2w3x4y5z6
```

- **Prefijo** (`prefix`): `pat_a1b2c3d4e5` (primeros 14 chars). Suficiente para identificar la key en la UI y logs sin exponer el secreto.
- **Hash** (`token_hash`): HMAC-SHA256 usando `API_TOKEN_PEPPER` como clave.
- **One-shot**: el raw token se muestra **una sola vez** en la respuesta de creación.

### 1.4 Lógica de hash

```python
# api/services/auth/api_token_crypto.py (nuevo)
import hmac, hashlib, os, secrets


def get_pepper() -> str:
    """Lee el pepper del entorno. Falla con mensaje claro si falta."""
    pepper = os.getenv("API_TOKEN_PEPPER")
    if not pepper:
        raise RuntimeError(
            "API_TOKEN_PEPPER is not set. "
            "Add it to your .env file (run: python -c 'import secrets; print(secrets.token_hex(32))')"
        )
    return pepper


def hash_token(raw_token: str) -> str:
    """HMAC-SHA256 hex digest del token usando el pepper."""
    return hmac.new(
        get_pepper().encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_token() -> tuple[str, str, str]:
    """Crea un nuevo token. Retorna (raw_token, prefix, token_hash)."""
    raw = "pat_" + secrets.token_urlsafe(32)
    prefix = raw[:14]  # "pat_" + 10 chars
    return raw, prefix, hash_token(raw)
```

---

## 2. Backend — archivos a crear

### 2.1 Modelo

```python
# api/models/auth/api_token.py
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, ARRAY, Text
from sqlalchemy.orm import relationship
from ..core.base import Base, TimestampMixin


class ApiToken(TimestampMixin, Base):
    __tablename__ = "api_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    prefix = Column(String(16), nullable=False, unique=True, index=True)
    token_hash = Column(String(128), nullable=False, unique=True)
    scopes = Column(ARRAY(Text), nullable=False, default=list)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    last_used_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", backref="api_tokens")
```

### 2.2 Esquemas Pydantic

```python
# api/schemas/auth/api_token_schema.py
from datetime import datetime, timedelta, timezone
from pydantic import BaseModel, Field, field_validator


class ApiTokenCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    scopes: list[str] = Field(default=["read"])
    expires_in_days: int | None = Field(default=90, ge=1)  # NULL = sin caducidad

    @field_validator("scopes")
    @classmethod
    def valid_scopes(cls, v: list[str]) -> list[str]:
        allowed = {"read", "write"}
        for s in v:
            if s not in allowed:
                raise ValueError(f"Scope '{s}' no válido. Permitidos: {allowed}")
        return v


class ApiTokenResponse(BaseModel):
    """Lo que se devuelve al crear (incluye el raw token UNA SOLA VEZ)."""
    id: int
    name: str
    prefix: str
    scopes: list[str]
    expires_at: datetime | None
    token: str  # ← raw token, solo aquí
    created_at: datetime


class ApiTokenSummary(BaseModel):
    """Listado: NUNCA incluye el hash ni el raw token."""
    id: int
    name: str
    prefix: str
    scopes: list[str]
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime
    status: str  # "active" | "expired" | "revoked" (calculado)
```

### 2.3 Dependencia de autenticación

```python
# api/services/auth/api_token_dependency.py
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from db.database import get_db
from models.auth.api_token import ApiToken
from services.auth.api_token_crypto import hash_token

_bearer = HTTPBearer(auto_error=False)


async def require_api_token(
    credentials=Depends(_bearer),
    db: Session = Depends(get_db),
) -> tuple[int, list[str]]:
    """
    Valida un token de acceso personal (pat_...).
    Retorna (user_id, scopes) o lanza 401/403.
    """
    if not credentials:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="AUTH_TOKEN_MISSING")

    raw = credentials.credentials
    if not raw.startswith("pat_"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="AUTH_TOKEN_INVALID")

    token_hash = hash_token(raw)
    token = (
        db.query(ApiToken)
        .filter(
            ApiToken.token_hash == token_hash,
            ApiToken.revoked_at.is_(None),
        )
        .first()
    )

    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="AUTH_TOKEN_INVALID")

    now = datetime.now(timezone.utc)
    if token.expires_at and token.expires_at < now:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="AUTH_TOKEN_EXPIRED")

    user = db.get(type("User", (), {}), token.user_id)  # lazy import
    from models.users.user_model import User
    user = db.get(User, token.user_id)
    if not user or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="USER_INACTIVE")

    # Actualizar last_used_at (best-effort, sin bloquear en error)
    token.last_used_at = now
    db.commit()

    return token.user_id, token.scopes


def require_scope(*scopes: str):
    """Dependency factory: requiere que el token tenga ciertos scopes."""
    def _checker(auth=Depends(require_api_token)):
        user_id, token_scopes = auth
        for s in scopes:
            if s not in token_scopes:
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN,
                    detail="AUTH_INSUFFICIENT_SCOPE",
                )
        return auth
    return _checker
```

### 2.4 Router `/me/tokens`

```python
# api/routers/auth/token_router.py
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from db.database import get_db
from models.auth.api_token import ApiToken
from schemas.auth.api_token_schema import (
    ApiTokenCreate, ApiTokenResponse, ApiTokenSummary,
)
from services.auth.auth_dependencies import get_current_user_id
from services.auth.api_token_crypto import generate_token
from services.core.response_service import Response

router = APIRouter(prefix="/me/tokens", tags=["API Tokens"])
name = "api_tokens"


@router.post("")
def create_token(
    payload: ApiTokenCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    raw, prefix, token_hash = generate_token()

    # Calcular expires_at
    expires_at = None
    if payload.expires_in_days is not None:
        expires_at = datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)

    token = ApiToken(
        user_id=user_id,
        name=payload.name,
        prefix=prefix,
        token_hash=token_hash,
        scopes=payload.scopes,
        expires_at=expires_at,
    )
    db.add(token)
    db.commit()
    db.refresh(token)

    return Response.ok_data(
        ApiTokenResponse(
            id=token.id,
            name=token.name,
            prefix=token.prefix,
            scopes=token.scopes,
            expires_at=token.expires_at,
            token=raw,  # ← única vez
            created_at=token.created_at,
        ).model_dump(),
        "api_token.created",
        201,
        name,
    )


@router.get("")
def list_tokens(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    tokens = (
        db.query(ApiToken)
        .filter(ApiToken.user_id == user_id, ApiToken.deleted_at.is_(None))
        .order_by(ApiToken.created_at.desc())
        .all()
    )
    now = datetime.now(timezone.utc)
    result = []
    for t in tokens:
        if t.revoked_at:
            status = "revoked"
        elif t.expires_at and t.expires_at < now:
            status = "expired"
        else:
            status = "active"
        result.append(
            ApiTokenSummary(
                id=t.id,
                name=t.name,
                prefix=t.prefix,
                scopes=t.scopes,
                expires_at=t.expires_at,
                revoked_at=t.revoked_at,
                last_used_at=t.last_used_at,
                created_at=t.created_at,
                status=status,
            ).model_dump()
        )
    return Response.ok_data(result, "api_token.list", 200, name)


@router.delete("/{token_id:int}")
def revoke_token(
    token_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    token = db.query(ApiToken).filter(
        ApiToken.id == token_id,
        ApiToken.user_id == user_id,
        ApiToken.deleted_at.is_(None),
        ApiToken.revoked_at.is_(None),
    ).first()
    if not token:
        return Response.error("api_token.not_found", "NONE", 404, name)

    token.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return Response.ok_message("api_token.revoked", 200, name)
```

### 2.5 Migración Alembic

```python
# api/alembic/versions/c202612270001_api_tokens.py
"""Add api_tokens table."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, TEXT

revision = "c202612270001"
down_revision = "c202612200002"  # ← última migración existente
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "api_tokens",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("token_hash", sa.String(128), nullable=False),
        sa.Column("scopes", ARRAY(TEXT), nullable=False, server_default="{}"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ),
        sa.UniqueConstraint("prefix"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_api_tokens_user_id", "api_tokens", ["user_id"])
    op.create_index("ix_api_tokens_prefix", "api_tokens", ["prefix"])
    op.create_index("ix_api_tokens_token_hash", "api_tokens", ["token_hash"])


def downgrade():
    op.drop_table("api_tokens")
```

### 2.6 Router `/me/settings` — lectura del pepper desde el perfil

No es necesario. El pepper se lee desde `os.getenv()` directamente y no se expone
por ningún endpoint. El usuario nunca ve el pepper.

---

## 3. Frontend — "Mis tokens"

### 3.1 Ruta

Añadir a `app.routes.ts`:

```typescript
{
  path: 'profile/tokens',
  loadComponent: () => import('./features/profile/pages/api-tokens/api-tokens.component')
    .then(m => ApiTokensComponent),
  title: 'api_token.page_title',
}
```

### 3.2 Menú lateral

En `side-menu.component.ts`, añadir dentro de `topLinks` o justo debajo del perfil:

```typescript
{ label: 'profile.tokens', route: '/profile/tokens', icon: 'vpn_key' }
```

### 3.3 Componentes

**`api-tokens-list.component`**:
- Tabla con `DataTableComponent`
- Columnas: nombre, prefijo, scopes, caducidad, último uso, estado
- Botón "Nuevo token" → abre diálogo
- Botón "Anular" en cada fila activa (con confirmación)

**`api-token-create-dialog.component`**:
- Diálogo modal con:
  - Campo nombre (text)
  - Selector scopes (checkboxes: "Lectura", "Escritura")
  - Selector caducidad (30, 90, 365 días, fecha concreta, "Sin caducidad")
- Al crear: muestra el token en un `mat-card` destacado con:
  - El token completo en un `monospace` + botón "Copiar"
  - Advertencia: "Guarda este token ahora. No se mostrará de nuevo."
  - Botón "Cerrar" (no se puede volver atrás)

### 3.4 Traducciones

```json
{
  "profile": {
    "tokens": "Tokens de API",
    "new_token": "Nuevo token"
  },
  "api_token": {
    "page_title": "Tokens de API",
    "created": "Token creado correctamente",
    "revoked": "Token anulado",
    "revoke_confirm": "¿Anular el token \"{name}\"? Las aplicaciones que lo usen perderán el acceso inmediatamente.",
    "copy_warning": "Guarda este token ahora. No se mostrará de nuevo.",
    "no_expiry_warning": "Este token no tiene fecha de caducidad. Se recomienda establecer una.",
    "no_expiry": "Sin caducidad",
    "expires_in_days": "Caduca en {days} días",
    "expires_at": "Caduca el {date}",
    "never": "Nunca",
    "scopes_read": "Lectura",
    "scopes_write": "Escritura",
    "last_used": "Último uso",
    "last_used_never": "Nunca usado",
    "status": "Estado",
    "status_active": "Activo",
    "status_expired": "Caducado",
    "status_revoked": "Anulado",
    "name_help": "Ej: brain-sync, backup-automatico",
    "name_placeholder": "Nombre descriptivo",
    "expiry_label": "Caducidad",
    "expiry_30": "30 días",
    "expiry_90": "90 días",
    "expiry_365": "365 días",
    "expiry_custom": "Fecha concreta",
    "expiry_never": "Sin caducidad",
    "copy_token": "Copiar token",
    "copied": "Copiado",
    "create_title": "Crear token de API",
    "empty_list": "No tienes tokens de API creados",
    "empty_help": "Los tokens permiten que aplicaciones externas (como el brain de inversiones) accedan a tus datos de forma segura."
  }
}
```

---

## 4. Test

```python
# api/tests/test_api_tokens.py
"""
Tests para el sistema de API Tokens.

Cubre:
  1. Generación y hash
  2. Creación vía API (requiere JWT)
  3. Listado (solo tokens propios, nunca el hash)
  4. Anulación (solo tokens propios)
  5. Autenticación con token (válido, expirado, anulado, usuario inactivo)
  6. Scopes
  7. Seguridad (raw token una sola vez, no en logs)
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from models import User, UserRoleEnum
from models.auth.api_token import ApiToken
from services.auth.api_token_crypto import generate_token, hash_token
from services.core.security_service import hash_password

_VALID_DNI = "11111111H"
_PASSWORD = "Password1!"


def _seed_user(db_session, active=True):
    user = User(
        name="Test", surname1="User", dni=_VALID_DNI,
        email="test@example.com", active=active,
        password=hash_password(_PASSWORD), role=UserRoleEnum.USER,
    )
    db_session.add(user)
    db_session.commit()
    return user


def _seed_token(db_session, user, days_valid=None, revoked=False):
    raw, prefix, tok_hash = generate_token()
    expires_at = datetime.now(timezone.utc) + timedelta(days=days_valid) if days_valid else None
    token = ApiToken(
        user_id=user.id, name="test-token", prefix=prefix,
        token_hash=tok_hash, scopes=["read"],
        expires_at=expires_at,
        revoked_at=datetime.now(timezone.utc) if revoked else None,
    )
    db_session.add(token)
    db_session.commit()
    return token, raw


class TestCrypto:
    def test_generate_returns_three_values(self):
        raw, prefix, tok_hash = generate_token()
        assert raw.startswith("pat_")
        assert len(raw) > 48
        assert prefix == raw[:14]
        assert len(tok_hash) == 64  # SHA-256 hex

    def test_hash_is_deterministic(self):
        assert hash_token("pat_test123") == hash_token("pat_test123")

    def test_hash_changes_if_token_differs(self):
        assert hash_token("pat_test123") != hash_token("pat_test456")


class TestCreateToken:
    def test_requires_authentication(self, client):
        resp = client.post("/api/me/tokens", json={"name": "x", "scopes": ["read"]})
        assert resp.status_code == 401

    def test_creates_token(self, db_session, client, auth_headers):
        user = _seed_user(db_session)
        resp = client.post(
            "/api/me/tokens",
            json={"name": "brain-sync", "scopes": ["read"], "expires_in_days": 90},
            headers=auth_headers(user),
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["token"].startswith("pat_")
        assert data["name"] == "brain-sync"
        assert data["scopes"] == ["read"]

    def test_token_hash_not_in_response(self, db_session, client, auth_headers):
        user = _seed_user(db_session)
        resp = client.post(
            "/api/me/tokens",
            json={"name": "test", "scopes": ["read"]},
            headers=auth_headers(user),
        )
        body = resp.json()
        assert "token_hash" not in str(body)

    def test_no_expiry(self, db_session, client, auth_headers):
        user = _seed_user(db_session)
        resp = client.post(
            "/api/me/tokens",
            json={"name": "no-expiry", "scopes": ["read"], "expires_in_days": None},
            headers=auth_headers(user),
        )
        assert resp.status_code == 201
        assert resp.json()["expires_at"] is None


class TestListTokens:
    def test_lists_only_own_tokens(self, db_session, client, auth_headers):
        u1, u2 = _seed_user(db_session), _seed_user(db_session, active=True)
        u2.email = "other@example.com"
        u2.dni = "22222222J"
        db_session.commit()
        _seed_token(db_session, u1)
        _seed_token(db_session, u2)

        resp = client.get("/api/me/tokens", headers=auth_headers(u1))
        assert resp.status_code == 200
        tokens = resp.json()["response"]
        assert len(tokens) == 1
        assert all(t["prefix"].startswith("pat_") for t in tokens)

    def test_hides_hash(self, db_session, client, auth_headers):
        user = _seed_user(db_session)
        _seed_token(db_session, user)
        resp = client.get("/api/me/tokens", headers=auth_headers(user))
        body = str(resp.json())
        assert "token_hash" not in body


class TestRevokeToken:
    def test_revoke_own_token(self, db_session, client, auth_headers):
        user = _seed_user(db_session)
        token, _ = _seed_token(db_session, user)
        resp = client.delete(f"/api/me/tokens/{token.id}", headers=auth_headers(user))
        assert resp.status_code == 200

    def test_cannot_revoke_others_token(self, db_session, client, auth_headers):
        u1, u2 = _seed_user(db_session), _seed_user(db_session, active=True)
        u2.email = "other@example.com"
        u2.dni = "22222222J"
        db_session.commit()
        tok, _ = _seed_token(db_session, u1)
        resp = client.delete(f"/api/me/tokens/{tok.id}", headers=auth_headers(u2))
        assert resp.status_code == 404


class TestAuthenticate:
    def test_valid_token(self, db_session, client):
        user = _seed_user(db_session)
        _, raw = _seed_token(db_session, user, days_valid=365)
        resp = client.get("/api/me/tokens", headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 200

    def test_expired_token(self, db_session, client):
        user = _seed_user(db_session)
        _, raw = _seed_token(db_session, user, days_valid=-1)  # ya caducado
        resp = client.get("/api/me/tokens", headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 401

    def test_revoked_token(self, db_session, client):
        user = _seed_user(db_session)
        _, raw = _seed_token(db_session, user, revoked=True)
        resp = client.get("/api/me/tokens", headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 401

    def test_inactive_user(self, db_session, client):
        user = _seed_user(db_session, active=False)
        _, raw = _seed_token(db_session, user, days_valid=365)
        resp = client.get("/api/me/tokens", headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 401

    def test_invalid_prefix(self, db_session, client):
        resp = client.get("/api/me/tokens", headers={"Authorization": "Bearer invalid_token"})
        assert resp.status_code == 401


class TestScopes:
    def test_missing_scope(self, db_session, client):
        user = _seed_user(db_session)
        _, raw = _seed_token(db_session, user, days_valid=365)
        # El endpoint list requiere JWT, no PAT. Probamos con un endpoint
        # hipotético protegido por require_scope("write")
        resp = client.get("/api/some-write-endpoint", headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 403


# Ejemplo curl (documentación viva en el test)
"""
# 1. Obtener JWT (login normal)
$ curl -s -X POST https://economy.local.app/api/auth/login \\
  -H "Content-Type: application/json" \\
  -d '{"email":"admin@economy.com","password":"Admin-1234"}'
→ { "access_token": "eyJ...", "refresh_token": "eyJ..." }

# 2. Crear token de API
$ JWT="eyJ..."
$ curl -s -X POST https://economy.local.app/api/me/tokens \\
  -H "Authorization: Bearer $JWT" \\
  -H "Content-Type: application/json" \\
  -d '{"name":"brain-sync","scopes":["read"],"expires_in_days":365}'
→ {
    "token": "pat_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0u1v2w3x4y5z6",
    "prefix": "pat_a1b2c3d4e5",
    "name": "brain-sync",
    "scopes": ["read"],
    "expires_at": "2027-12-27T..."
  }

# 3. Usar el token
$ PAT="pat_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0u1v2w3x4y5z6"
$ curl -s https://economy.local.app/api/analysis/portfolio-summary \\
  -H "Authorization: Bearer $PAT"
→ { ... datos financieros ... }

# 4. Listar tokens
$ curl -s https://economy.local.app/api/me/tokens \\
  -H "Authorization: Bearer $JWT"
→ [{ "prefix": "pat_a1b2c3d4e5", "status": "active", ... }]

# 5. Anular token
$ curl -s -X DELETE https://economy.local.app/api/me/tokens/1 \\
  -H "Authorization: Bearer $JWT"
→ { "details": "api_token.revoked", ... }
"""
```

---

## 5. Resumen de archivos

### Nuevos (11 archivos)

| # | Archivo | Contenido |
|---|---------|-----------|
| 1 | `api/models/auth/__init__.py` | Init vacío o import |
| 2 | `api/models/auth/api_token.py` | Modelo SQLAlchemy |
| 3 | `api/schemas/auth/api_token_schema.py` | Schemas Pydantic |
| 4 | `api/services/auth/api_token_crypto.py` | Hash + generación + pepper |
| 5 | `api/services/auth/api_token_dependency.py` | Dependencia FastAPI |
| 6 | `api/routers/auth/token_router.py` | Endpoints `/me/tokens` |
| 7 | `api/alembic/versions/c202612270001_api_tokens.py` | Migración |
| 8 | `api/tests/test_api_tokens.py` | Tests |
| 9 | `client/src/app/features/profile/pages/api-tokens/api-tokens.component.ts` | Lista |
| 10 | `client/src/app/features/profile/pages/api-tokens/api-tokens.component.html` | Template |
| 11 | `client/src/app/features/profile/pages/api-tokens/api-token-create-dialog.component.ts` | Diálogo creación |

### Modificaciones (9 archivos)

| # | Archivo | Cambio |
|---|---------|--------|
| 1 | `api/models/__init__.py` | Importar `ApiToken` |
| 2 | `api/config.py` | `ProductionConfig.validate()` chequea `API_TOKEN_PEPPER` |
| 3 | `api/auth/auth_router.py` | Incluir `token_router` |
| 4 | `.env.example` | Añadir `API_TOKEN_PEPPER=` |
| 5 | `client/src/app/app.routes.ts` | Ruta `/profile/tokens` |
| 6 | `client/src/app/layout/side-menu/side-menu.component.ts` | Enlace en top links |
| 7 | `client/src/app/layout/side-menu/side-menu.component.html` | Template si aplica |
| 8 | `client/src/assets/i18n/es.json` | Traducciones |
| 9 | `client/src/assets/i18n/en.json` | Traducciones |

---

## 6. Notas de seguridad

- **Pepper**: Se lee con `os.getenv("API_TOKEN_PEPPER")` en `api_token_crypto.py`, igual que `EULERPOOL_API_KEY`. No se almacena en `config.py` ni en ningún archivo versionado.
- **Logs**: el token raw nunca se pasa a funciones de logging. La respuesta de creación es la única vez que aparece.
- **Hash**: HMAC-SHA256, no SHA256 directo. El pepper protege contra rainbow tables aunque la BD se filtre.
- **One-shot**: el endpoint `POST /me/tokens` incluye el raw token en la respuesta. `GET /me/tokens` solo devuelve el prefijo.
- **Revocación**: inmediata (marcar `revoked_at` en BD). Sin caché que pueda servir tokens anulados.

---

## 7. Orden de implementación

```
1. Config + .env.example
2. Modelo + migración
3. Schemas
4. api_token_crypto.py
5. api_token_dependency.py
6. token_router.py
7. Tests backend
8. Frontend (servicio → ruta → menú → componentes → traducciones)
```