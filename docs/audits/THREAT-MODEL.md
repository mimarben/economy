# Threat model: Economy
<!-- threat-model-format: 1 -->

> Draft written by an agent before the security audit. It states what the code
> and deployment files currently show; owner review is required. Entries marked
> `(assumed)` were derived and have not been confirmed by an owner.

## System
Economy is a household personal-finance web application: a FastAPI backend
(PostgreSQL or SQLite; JWT auth), an Angular 21 SPA served as static files by
nginx, an optional local AI classification service (llama.cpp-compatible), and
market-data integrations (Yahoo Finance, Eulerpool). It is self-hosted on a
single host with Docker Compose; production images are built in CI and the
application is served behind Nginx Proxy Manager (per `docs/deploy/`). Tests,
documentation, backups and tooling under `.claude/` do not ship in the
application images (assumed from Dockerfiles and compose files).

## Principals
- P1 Anonymous network client: anyone who can reach the published web/API
  (LAN or internet via the reverse proxy; exact exposure is a deployment fact).
  Controls unauthenticated HTTP requests (register, login, refresh, health,
  OpenAPI docs). Trusted for: nothing.
- P2 Authenticated user (default role `user`; roles also include `editor` and
  `guest`): presents an access/refresh JWT. Controls request bodies, query and
  path parameters, uploaded/imported data and requested record ids. Trusted
  for: own account and own financial records only (assumed; household sharing
  rules are not stated in the repository).
- P3 Administrator (`role == "administrator"`): P2 with admin endpoints and
  cross-user views (summaries/positions accept a null user filter). Trusted
  for: management of all users and access to all users' data.
- P4 Operator/deployer: controls environment files, database, backups and
  deployment pipeline. Trusted for: full infrastructure and data access.
- P5 External data source/services (Yahoo Finance, Eulerpool, local AI
  service): controls outbound HTTP response bodies consumed by providers and
  the AI service. Trusted only as data, never for code execution.

## Assets
- A1 User accounts and PII: name, DNI, email, telephone, password hashes, role.
- A2 Financial records: accounts, balances, transfers, expenses, incomes,
  investments, instruments, positions/trades, cards, savings, summaries.
- A3 Session material: JWT access/refresh tokens, role claims, revocation state.
- A4 Secrets and configuration: JWT_SECRET_KEY, PostgreSQL credentials,
  EULERPOOL_API_KEY, `.env`/`.env.prod` values.
- A5 Availability and integrity of the API, database and host.
- A6 Household membership relations and application logs (may contain PII).

## Wanted
- W1 Cross-user or cross-household read, modification or deletion (IDOR /
  missing ownership checks) through ID-addressed CRUD, summary, position,
  household or import endpoints. Where: S2. Why: multi-user financial data
  with role separation. (assumed)
- W2 Authentication/session failures: token forgery, weak or default JWT
  secret, refresh/logout/revocation gaps, password policy or reset exposure,
  login rate-limit bypass. Where: S1, S2, S6. (assumed)
- W3 Privilege escalation: non-admin reaching administrator-only operations or
  cross-user views via role claims or user update fields. Where: S1, S2.
  (assumed)
- W4 Secret exposure: credentials/keys/tokens committed to tracked files,
  written to logs or bundled into the client; insecure defaults in a deployed
  configuration. Where: S4, S6, S3. (assumed)
- W5 Client-side compromise: stored/reflected XSS, unsafe rendering of imported
  content, or token theft from browser storage. Where: S4. (assumed)
- W6 Input-handling and outbound-request abuse: injection, unsafe spreadsheet/
  XML parsing, SSRF or resource exhaustion through imports, AI classification
  and market-data endpoints. Where: S5, S2. (assumed)
- W7 Deployment boundary violations: unauthenticated reachability of
  API/docs/DB, proxy header trust or client-IP spoofing that defeats rate
  limiting or URL filtering. Where: S3, S6. (assumed)

## Not wanted
(No owner-stated exclusions yet.)

## Validation
- V1 A finding names the request (method, path, body/header shape), the
  principal that sends it, the handler-to-sink path in the code, and the gain
  beyond what that principal can already do.
- V2 Authorization findings must show the absent or bypassed ownership/role
  check and that the affected record belongs to another principal. A fact
  outside the repository (proxy, deployment, external service) must be stated
  as `holds_if` / needs-validation rather than assumed.
- V3 Token/secret findings must name the signing/verification code or the
  tracked file/line holding the secret and explain how an attacker controls
  the secret/claim or reads the exposed value.
- V4 Reviews are source-only and execute nothing. Findings cite file and
  symbol/line; `api/tests` (pytest) exists but no test command is required.

## Surfaces
### S1 Public authentication API
- paths: `api/routers/auth/**`, `api/services/auth/**`, `api/schemas/auth/**`, `api/services/core/security_service.py`
- reached by: P1, P2
- input: registration/login payloads (email, password, DNI, phone), bearer
  access/refresh tokens, client IP for rate limiting.
- invariants:
  - I1 Access tokens expire after 15 minutes, refresh tokens after 30 days,
    tokens are HS256-signed and the `type` claim must match (`access` /
    `refresh`). Enforced: `api/services/auth/jwt_service.py`
    `_create_token`, `decode_token`.
  - I2 Passwords are stored as bcrypt hashes (cost 12). Enforced:
    `api/services/core/security_service.py` `hash_password`.
  - I3 Login failures are limited to 5 per 5 minutes per client-IP+email key.
    Enforced: `api/services/auth/rate_limiter.py` `login_rate_limiter`,
    `api/routers/auth/auth_router.py` `login`.
  - I4 Revoked token JTIs are rejected until their original `exp`. Enforced:
    `api/services/auth/auth_dependencies.py` `_require_token`,
    `api/services/auth/token_store.py` `RevokedTokenStore.is_revoked`.
  - I5 Role claim in access tokens is minted from the database user at login
    and refresh. Enforced: `api/services/auth/auth_service.py` `login`,
    `refresh`.
- sinks: token issuance, session/revocation state, user creation, password
  change, user PII responses, logs.

### S2 Authenticated data API
- paths: `api/routers/expenses/**`, `api/routers/incomes/**`, `api/routers/finance/**`, `api/routers/investments/**`, `api/routers/savings/**`, `api/routers/cards/**`, `api/routers/category_rules/**`, `api/routers/summaries/**`, `api/routers/imports/**`, `api/routers/households/**`, `api/routers/users/**`, `api/routers/ai/**`, `api/routers/core/**`, `api/routers/__init__.py`, `api/services/users/**`, `api/services/households/**`, `api/services/finance/**`, `api/services/expenses/**`, `api/services/incomes/**`, `api/services/investments/**`, `api/services/savings/**`, `api/services/cards/**`, `api/services/rules/**`, `api/services/summaries/**`, `api/services/imports/**`, `api/services/core/**`, `api/schemas/**`, `api/models/**`, `api/repositories/**`
- reached by: P2, P3
- input: JSON bodies, path/query ids, pagination parameters, imported
  transaction lists; bearer token claims (`sub`, `role`).
- invariants:
  - I1 Every router in `_protected_routers` is registered with dependency
    `require_access_token`; only `auth_router` and `/health` are public.
    Enforced: `api/routers/__init__.py` `register_routers`, `api/app.py`
    `create_app`.
  - I2 User endpoints restrict own-record access (`user_id == current_user_id`)
    and administrator-only create/list/password-reset use
    `require_role("administrator")`. Enforced: `api/routers/users/user_router.py`
    `_require_admin`, `get_user`, `update_user`, `delete_user`.
  - I3 The user-scoped expense listing rejects a `user_id` different from the
    token subject. Enforced: `api/routers/expenses/expense_router.py`
    `get_user_expenses`.
  - I4 Summary and position views pass a null user filter only when the token
    role is `administrator`, otherwise the caller's own id. Enforced:
    `api/routers/summaries/summary_router.py`, `api/routers/investments/position_router.py`.
  - I5 Bulk transaction imports validate input through `BulkImportRequest`.
    Enforced: `api/routers/imports/import_router.py` `import_transactions_bulk`.
- sinks: database CRUD over financial/PII records, soft-delete, balance
  recalculation, imported rows, external calls from market/AI endpoints.

### S3 Application shell, configuration and error handling
- paths: `api/app.py`, `api/config.py`, `api/services/core/response_service.py`, `api/utils/**`, `api/db/**`
- reached by: P1, P2, P4
- input: `lang` query parameter, `Accept-Language` header, malformed request
  bodies, request state, environment configuration.
- invariants:
  - I1 The request locale is set for the request and reset in `finally`.
    Enforced: `api/app.py` `select_locale`.
  - I2 Unhandled exceptions are mapped to generic `INTERNAL_ERROR` without
    exception text. Enforced: `api/app.py` `handle_exception`.
  - I3 Production configuration refuses to start without `JWT_SECRET_KEY`.
    Enforced: `api/config.py` `ProductionConfig.validate`; token signing also
    fails when the secret is missing: `api/services/auth/jwt_service.py`
    `_secret_key`.
  - I4 Production CORS origins are read from `ALLOWED_ORIGINS`. Enforced:
    `api/config.py` `ProductionConfig.CORS`, `api/app.py` `create_app`.
- sinks: logs (including request validation bodies), HTTP error responses,
  database engine/session bootstrap, process environment.

### S4 Angular single-page client
- paths: `client/src/**`, `client/package.json`, `client/nginx.prod.conf`
- reached by: P1, P2
- input: browser URL/routes, API responses, localStorage session values,
  spreadsheet files imported client-side (`xlsx`).
- invariants:
  - I1 Authenticated routes require a stored token and a non-expired
    inactivity window. Enforced: `client/src/app/core/guards/auth.guard.ts`
    `authGuard`, `client/src/app/services/auth/auth.service.ts` `hasToken`.
  - I2 Administrator routes require token and `isAdmin()`. Enforced:
    `client/src/app/core/guards/admin.guard.ts` `adminGuard`.
  - I3 The HTTP interceptor attaches `Authorization: Bearer <token>` to
    non-auth, non-asset requests. Enforced:
    `client/src/app/services/core/http.interceptor.ts` `addHeaders`.
  - I4 Production nginx proxies `/api/` to the backend on the same origin.
    Enforced: `client/nginx.prod.conf` `location /api/`.
- sinks: DOM rendering, localStorage token storage, file parsing, API calls.

### S5 External providers and AI classification
- paths: `api/services/investments/yahoo_market_provider.py`, `api/services/investments/eulerpool_market_provider.py`, `api/services/investments/market_provider.py`, `api/routers/investments/market_quote_router.py`, `api/services/ai/**`, `api/routers/ai/**`
- reached by: P2, P5
- input: ticker/ISIN/exchange identifiers from requests, arbitrary transaction
  JSON and rules sent to `/transactions/classify`, HTTP responses from Yahoo,
  Eulerpool and the local AI service.
- invariants:
  - I1 Outbound market-data HTTP calls use the configured timeout. Enforced:
    `api/services/investments/eulerpool_market_provider.py` `_open_json`,
    `api/services/investments/yahoo_market_provider.py` `_open_json`.
  - I2 The AI classification HTTP call uses a 45-second timeout. Enforced:
    `api/services/ai/transaction_ai_service.py` `_classify_batch`.
  - I3 Eulerpool request URLs are masked before being logged. Enforced:
    `api/services/investments/eulerpool_market_provider.py` `_mask_url`.
- sinks: outbound HTTP requests, parsing of remote/AI responses, AI prompt
  content, database reads of categories.

### S6 Deployment, proxy and operations
- paths: `docker-compose.yml`, `docker-compose.prod.yml`, `nginx/**`, `backups/**`, `.github/workflows/**`, `Makefile`, `.gitignore`, `.env.example`
- reached by: P1, P4
- input: environment files and image version, proxy headers (`X-Forwarded-*`,
  `X-Real-IP`), deployment artifacts and backups, git tags/branches triggering
  CI builds.
- invariants:
  - I1 In production, PostgreSQL publishes no host port and is reachable only
    on the internal `economy-net` bridge; the frontend binds to the LAN
    interface. Enforced: `docker-compose.prod.yml` `services.postgres`,
    `services.frontend`, `networks`.
  - I2 Production backend runs with `APP_ENV=production`. Enforced:
    `docker-compose.prod.yml` `services.backend.environment`.
  - I3 `.env` and `.env.prod` are git-ignored. Enforced: `.gitignore`.
  - I4 CI publishes images only on version tags with `permissions: contents:
    read, packages: write`. Enforced: `.github/workflows/ci.yml`.
- deployment facts: production backend sets `FORWARDED_ALLOW_IPS: "*"`, so it
  trusts `X-Forwarded-*` headers from any peer on the Docker network; the
  reverse-proxy/frontend chain is the only intended public path (assumed
  deployment; not verified from source alone).
- sinks: host files (DB volume, logs), container network, database backups,
  CI registry tokens.

## Global invariants
- G1 Password material is never stored in plaintext: registration and password
  changes hash with bcrypt. Enforced: `api/services/auth/auth_service.py`
  `register`, `change_password`; `api/services/users/user_service.py`.
- G2 Protected API routers are mounted via a single registration function
  that adds `require_access_token`. Enforced: `api/routers/__init__.py`
  `register_routers`.
- G3 Production refuses to start without an explicit JWT signing secret.
  Enforced: `api/config.py` `ProductionConfig.validate`.
- G4 Secret environment files are excluded from version control by
  `.gitignore`.
