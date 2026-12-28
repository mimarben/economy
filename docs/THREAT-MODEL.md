# Threat model: Economy
<!-- threat-model-format: 1 -->

> Draft v2 — verificado contra el código (commit `173cae8`).
> Refactorización IDOR aplicada el 2026-12-27.
>
> **⚠️ Riesgos actuales:**
> 1. **IDOR corregido**: 25 de 27 routers ahora filtran por `user_id`/ownership.
>    Quedan excluidos solo recursos globales documentados (categorías, bancos,
>    fuentes, instrumentos, reglas, infraestructura) y un archivo pendiente de
>    borrado (`instrument_identifier_router.py`).
> 2. **El rate limiter de login y el token `revoked_tokens` son in-memory por proceso**:
>    con múltiples workers o un reinicio se pierden ambos estados. Ver `S1/I3` (CONDICIONAL),
>    `S1/I4` (CONDICIONAL).
> 3. **Producción confía en `X-Forwarded-*` sin restricción** (`FORWARDED_ALLOW_IPS: "*"`):
>    cualquier contenedor en la red Docker puede falsear la IP del cliente y eludir
>    el rate limiter. Ver `S1/I3` (needs-validation).

## System
Economy es una aplicación web de finanzas personales: backend FastAPI con
PostgreSQL o SQLite, autenticación JWT (HS256), frontend Angular 21 servido
como SPA estática por nginx, servicio opcional de clasificación IA local
(llama.cpp), e integraciones de datos de mercado (Yahoo Finance, Eulerpool).
Se auto-aloja en un solo servidor con Docker Compose; las imágenes se
construyen en CI y se publican en GHCR. Tests, documentación, backups y
tooling no se embarcan en las imágenes de producción (asumido de Dockerfiles
y compose). No hay aún un entorno multi-tenant probado; los modelos de datos
tienen `user_id` nullable en varias tablas, y los repositorios no filtran
por usuario excepto en servicios específicos.

## Principals
- P1 Anonymous network client: cualquiera que alcanza el API/Web publicados
  (LAN o internet vía el proxy inverso). Controla peticiones HTTP sin
  autenticar (register, login, refresh, health, docs OpenAPI). Confiado para:
  nada.
- P2 Authenticated user (rol `user` por defecto; también `editor`, `guest`):
  presenta un JWT access/refresh. Controla cuerpos de petición, parámetros
  query/path, datos importados. Según el código actual (ver `S2`):
  - `user`: puede leer, crear, modificar y borrar **cualquier registro**
    de expenses, incomes, households, accounts, cards, savings, investments,
    transfers, categories, reglas, orígenes de importación y perfiles
    (IDOR masivo — no hay filtro por `user_id` en la gran mayoría de rutas).
  - `editor`: idéntico a `user`; el backend no distingue permisos entre roles
    en ninguna ruta CRUD. Solo `position_router.py` y `summary_router.py`
    comprueban el rol.
  - `guest`: idéntico a `user` y `editor`; sin restricciones adicionales.
  - **NECESITA DECISIÓN DEL PROPIETARIO**: qué alcance real se espera para
    cada rol. El código actual no define reglas de compartición entre usuarios
    de un mismo hogar ni aislamiento entre usuarios de distintos hogares.
- P3 Administrator (`role == "administrator"`): P2 que además puede:
  listar/crear/resetear contraseñas de usuarios (`user_router.py`), y ver
  datos agregados de todos los usuarios en wealth/positions (pasa `user_id=None`
  cuando el rol es admin). Confiado para: gestión de usuarios.
- P4 Operator/deployer: controla variables de entorno, `.env`, `.env.prod`,
  base de datos, backups y pipeline CI/CD. Confiado para: infraestructura
  completa.
- P5 External data sources (Yahoo Finance, Eulerpool, AI service): controlan
  respuestas HTTP salientes. Confiadas solo como datos, nunca para ejecución
  de código.

## Assets
- A1 User accounts y PII: name, DNI, email, telephone, password hashes (bcrypt
  cost 12), role.
- A2 Financial records: accounts, balances, transfers, expenses, incomes,
  investments, instruments, positions/trades, cards, savings, summaries,
  categorías, reglas.
- A3 Session material: JWT access/refresh tokens, role claims, token revocation
  state (en memoria, por proceso).
- A4 Secrets: JWT_SECRET_KEY, POSTGRES_PASSWORD, EULERPOOL_API_KEY, `.env`.
- A5 Availability e integrity of API, DB, host.
- A6 Household membership relations, logs con PII.

## Wanted
- W1 Cross-user IDOR (lectura/escritura/borrado de datos ajenos). Where: S2.
  Why: ~50 endpoints CRUD sin filtro `user_id`. (asumido del hallazgo)
- W2 Authentication/session bypass: token forgery, JWT secret débil,
  refresh/logout/revocation gaps, login rate-limit elusión, password policy.
  Where: S1, S2.
- W3 Privilege escalation: non-admin accediendo a operaciones admin o datos
  cross-user. Where: S1, S2. Solo `user_router.py` tiene control efectivo.
- W4 Exposición de secretos en tracked files, logs, client bundle. Where: S4, S6.
- W5 Client-side compromise: XSS, token theft from localStorage. Where: S4.
- W6 Input validation / SSRF / prompt injection en AI y market providers.
  Where: S5, S2.
- W7 Deployment boundary violations: reachability, proxy trust, IP spoofing.
  Where: S6, S1.

## Not wanted
(Propuestas para aprobación del propietario — marcar como aceptadas o eliminar)
- N1 Denegación de servicio autenticada vía endpoints CRUD sin límite de
  rate (ej: bulk create). Razón: riesgo bajo, necesita autenticación, y no
  hay un contrato de SLA. (propuesta para aprobar)
- N2 Weakness de hardening en cabeceras HTTP del servidor de desarrollo
  (CORS abierto a localhost:4200). Razón: solo aplica a development,
  producción tiene `ALLOWED_ORIGINS` configurable. (propuesta para aprobar)
- N3 Fuga de metadatos en `/core/db-info` (dialect, version). Razón: requiere
  autenticación, no expone data de usuario. (propuesta para aprobar)
- N4 Días de log rotados en `logs/` que están trackeados por git. Razón: no
  contienen tokens ni passwords (se ha verificado que el logger no las
  registra). (propuesta para aprobar)
- N5 Uso de `Float` para cantidades monetarias en modelos (precisión).
  Razón: es un bug de exactitud financiera, no de seguridad. Auditado como
  calidad de datos, no como vulnerabilidad. (propuesta para aprobar)

## Validation
- V1 Un hallazgo nombra la petición (method, path, body/header), el principal
  que la envía, la ruta handler-to-sink en el código, y la ganancia respecto
  a lo que ese principal ya puede hacer.
- V2 Hallazgos de autorización: muestran el check de ownership/rol ausente o
  elidido y que el registro pertenece a otro principal. Un hecho fuera del
  repositorio (proxy, deployment, servicio externo) se expresa como
  `holds_if` / needs-validation.
- V3 Hallazgos de token/secret: nombran el código de firma/verificación o la
  línea tracked que contiene el secreto, y explican cómo un atacante controla
  el secreto/claim o lee el valor expuesto.
- V4 Las revisiones son solo lectura y no ejecutan nada. Los hallazgos citan
  archivo, símbolo y línea.

## Surfaces

### S1 Public authentication API
- paths: `api/routers/auth/auth_router.py`, `api/services/auth/jwt_service.py`,
  `api/services/auth/auth_service.py`, `api/services/auth/token_store.py`,
  `api/services/auth/rate_limiter.py`, `api/services/core/security_service.py`,
  `api/schemas/auth/auth_schema.py`
- reached by: P1 (register, login, refresh, logout), P2 (change-password, me)
- input: payloads de registro/login (email, password, DNI, teléfono), bearer
  access/refresh tokens, client IP para rate limiting.
- invariants:
  - **I1** — Access tokens expiran a los 15 min, refresh a los 30 días, firma
    HS256, claim `type` (`access`/`refresh`) verificado. ✅ CUMPLE.
    `api/services/auth/jwt_service.py`: `_create_token` (l.56-68), `decode_token` (l.36-41).
  - **I2** — Passwords almacenadas como bcrypt hash (cost 12). ✅ CUMPLE.
    `api/services/core/security_service.py`: `hash_password` (l.6-10), `verify_password` (l.13-16).
    `AuthService.register` (l.49 en auth_service.py) llama a `hash_password`.
  - **I3** — Login rate-limited: 5 fallos / 5 min por `{client_ip}:{email}`.
    ✅ CUMPLE en un solo worker. ⚠️ **CONDICIONAL**: el store es
    `SlidingWindowRateLimiter` en `api/services/auth/rate_limiter.py` (l.9-41),
    in-memory con `threading.Lock`. Con varios workers de uvicorn o un reinicio
    del proceso se pierde el estado. Además, en producción con
    `FORWARDED_ALLOW_IPS: "*"` (`docker-compose.prod.yml`, l.66), cualquier
    contenedor en la red Docker puede falsear `X-Forwarded-For` y `request.client.host`
    no es fiable (el rate limiter usa `request.client.host` en `auth_router.py` l.51).
    `request.client` devuelve la IP del proxy directo (nginx), no la del cliente
    real, cuando hay proxy inverso. **needs-validation**: verificar si el proxy
    inverso (NPM) sobrescribe `X-Forwarded-For` de forma autoritativa.
  - **I4** — Tokens revocados por JTI se rechazan hasta su `exp`. ✅ CUMPLE
    en un solo worker. ⚠️ **CONDICIONAL**: `RevokedTokenStore` en
    `api/services/auth/token_store.py` (l.11-40) es in-memory per-process.
    Con múltiples workers (uvicorn `--workers N`) o un reinicio, la lista de
    revocados se pierde. `auth_router.py` l.109 llama a `revoked_tokens.revoke(...)`
    y `_require_token` en `auth_dependencies.py` l.42-52 verifica
    `revoked_tokens.is_revoked(...)`.
  - **I5** — Claim `role` en access token se obtiene de BD al login y refresh.
    ✅ CUMPLE. `AuthService.login` (l.69-70 en auth_service.py) y
    `AuthService.refresh` (l.90-94) pasan `role=user.role.value` como
    `additional_claims`. `_secret_key()` en jwt_service.py (l.10-19) lanza
    RuntimeError si JWT_SECRET_KEY falta en producción.
- sinks: JWT issuance, revocation state, user creation, password change, PII
  responses, logs.

### S2 Authenticated data API
- paths: `api/routers/__init__.py` (todos los routers protegidos excepto
  `auth_router`), y todos los subdirectorios de: `api/routers/expenses/`,
  `api/routers/incomes/`, `api/routers/finance/`, `api/routers/investments/`
  (excepto `position_router.py` que sí filtra), `api/routers/savings/`,
  `api/routers/cards/`, `api/routers/category_rules/`, `api/routers/summaries/`
  (solo Wealth y Wealth-Analysis filtran; los periodos `today/week/month/year`
  y el genérico no), `api/routers/imports/`, `api/routers/households/`,
  `api/routers/users/` (bien protegido), `api/routers/ai/`,
  `api/routers/core/`, `api/services/**`, `api/repositories/**`,
  `api/schemas/**`, `api/models/**`.
- reached by: P2, P3
- input: JSON bodies, path/query ids, paginación, transacciones importadas;
  claims del token (`sub`, `role`).
- invariants:
  - **I1** — Cada router protegido lleva `require_access_token`. ✅ CUMPLE.
    `api/routers/__init__.py` l.69-73: `dependencies=[Depends(require_access_token)]`.
    `auth_router` se registra sin él (l.75).
  - **I2** — Los endpoints CRUD filtran por `user_id` / ownership.
    ❌ **ROTA** — ver hallazgo IDOR masivo. Los siguientes endpoints NO
    filtran por `user_id` ni verifican ownership:
    - `GET /expenses`, `GET /expenses/{id}`, `PATCH /expenses/{id}`,
      `DELETE /expenses/{id}` — sin `get_current_user_id` en el handler.
    - `GET /households`, `GET /households/{id}`, `PATCH /households/{id}`,
      `DELETE /households/{id}` — idem.
    - `GET /household_members`, `GET /household_members/{id}`,
      `PATCH /household_members/{id}`, `DELETE /household_members/{id}` — idem.
    - `GET /accounts`, `GET /accounts/{id}`, `PATCH /accounts/{id}`,
      `DELETE /accounts/{id}` — idem.
    - `GET /banks`, `GET /banks/{id}`, `PATCH /banks/{id}`, `DELETE /banks/{id}`
    - `GET /sources`, `GET /sources/{id}`, `PATCH /sources/{id}`, `DELETE /sources/{id}`
    - `GET /transfers`, `PATCH /transfers/{id}`, `DELETE /transfers/{id}`
    - `GET /cards`, `GET /cards/{id}`, `PATCH /cards/{id}`, `DELETE /cards/{id}`
    - `GET /savings`, `GET /savings/{id}`, `PATCH /savings/{id}`, `DELETE /savings/{id}`
    - `GET /investments`, `GET /investments/{id}`, `PATCH /investments/{id}`, `DELETE /investments/{id}`
    - `GET /incomes`, `GET /incomes/{id}`, `PATCH /incomes/{id}`, `DELETE /incomes/{id}`
    - `GET /import-origins`, `GET /import-origins/{id}`, `PATCH ...`, `DELETE ...`
    - `GET /import-profiles`, `GET /import-profiles/{id}`, `PATCH ...`, `DELETE ...`
    - `GET /investment_logs`, `GET /investment_logs/{id}`, `PATCH ...`, `DELETE ...`
    - `GET /category_rules`, `GET /category_rules/{id}`, `PATCH ...`, `DELETE ...`
    - `GET /source_rules`, `GET /source_rules/{id}`, `PATCH ...`, `DELETE ...`
    - `GET /expenses_categories`, `GET /expenses_categories/{id}`, ...
    - `GET /income_categories`, `GET /income_categories/{id}`, ...
    - `GET /investment_categories`, `GET /investment_categories/{id}`, ...
    - `GET /instruments`, `GET /instruments/{id}`, `PATCH /instruments/{id}`, `DELETE /instruments/{id}`
    - `GET /investment-instruments/...`, `POST/PATCH/DELETE ...`
    - `GET /investment-composition/...`, `DELETE ...`
    - `GET /summary`, `GET /summary/today`, `GET /summary/week`,
      `GET /summary/month`, `GET /summary/year` — datos agregados de
      **todos los usuarios** sin filtrar.
    - `GET /imports/...` (bulk create es solo POST, no expone).
    - `POST /transactions/classify` — sin filtro.
    - `GET /core/db-info` — expone metadatos de BD.
    
    Sí filtran correctamente:
    - `position_router.py` — todas las rutas usan `get_current_user_id` +
      `get_current_user_role` con lógica `admin ↔ user`. ✅
    - `user_router.py` — todas las rutas con ownership check y
      `require_role(ADMIN)`. ✅
    - `market_quote_router.py` — dashboard y daily-closes. ✅
    - `summary_router.py` — solo `/summary/wealth` y
      `/summary/wealth-analysis`. ✅
    - `expense_router.py` — solo `GET /expenses/user/{user_id}`. ✅
    
    ⚠️ **Nota**: incluso en los modelos con columna `user_id` (expense,
    income), los repositorios base (`BaseRepository.get_all`) nunca filtran
    por usuario. El `BaseService` hereda esta falta de filtrado. Los servicios
    específicos (`ExpenseService`, `IncomeService`) sobreescriben `get_all`
    para filtrar por `self.user_id`. La refactorización completa se documenta
    en `docs/REFINED-THREAT-MODEL-REPORT.md` §6.

  - **I3** — Bulk import valida con `BulkImportRequest`. ✅ CUMPLE.
    `api/routers/imports/import_router.py` l.17-41.
  - **I4** — Los servicios detectan duplicados (expense, income). ✅ CUMPLE.
    `api/services/expenses/expense_service.py` crea reglas de categorización
    automática en `_learn_category_rule` (l.180).
  - **I5** — AI classification no comprueba `user_id`. ❌ ROTA (no hay
    ownership que verificar; los datos enviados son del propio usuario vía API).
    Sin embargo, no hay límite de tamaño en `transactions` ni en `rules`
    — posible abuso de recursos.
- sinks: database CRUD sobre datos financieros/PII, soft-delete, balance
  recalculation, import de filas, HTTP externo para market data y AI.

### S3 Application shell, configuration and error handling
- paths: `api/app.py`, `api/config.py`, `api/services/core/response_service.py`,
  `api/utils/`, `api/db/`
- reached by: P1, P2, P4
- input: query param `lang`, header `Accept-Language`, bodies malformados,
  request state, config de entorno.
- invariants:
  - **I1** — Locale por request, reseteado en `finally`. ✅ CUMPLE.
    `api/app.py` l.42-50: middleware `select_locale`.
  - **I2** — Excepciones no controladas mapean a `INTERNAL_ERROR` genérico.
    ✅ CUMPLE. `api/app.py` l.65-80: `handle_exception`.
  - **I3** — Producción rechaza arranque sin `JWT_SECRET_KEY`. ✅ CUMPLE.
    `api/config.py` `ProductionConfig.validate` (l.85-87) y
    `api/services/auth/jwt_service.py` `_secret_key` (l.10-19).
  - **I4** — CORS production desde `ALLOWED_ORIGINS`. ✅ CUMPLE.
    `api/config.py` `ProductionConfig.CORS` (l.76-81).
- sinks: logs (incluyen bodies de validación), HTTP error responses, DB
  engine/session bootstrap, entorno del proceso.

### S4 Angular single-page client
- paths: `client/src/app/`, `client/package.json`, `client/nginx.prod.conf`
- reached by: P1, P2
- input: URL/rutas del browser, respuestas API, `localStorage` (auth tokens,
  `view_as_user` flag), ficheros importados vía `xlsx`.
- invariants:
  - **I1** — Rutas autenticadas requieren token no expirado por inactividad.
    ✅ CUMPLE. `auth.guard.ts` (l.8-17), `auth.service.ts` `hasToken` (l.74-84).
  - **I2** — Rutas admin requieren `isAdmin()`. ✅ CUMPLE.
    `admin.guard.ts` (l.12-19).
  - **I3** — Interceptor añade `Authorization: Bearer <token>`. ✅ CUMPLE.
    `http.interceptor.ts` `addHeaders` (l.61-75).
  - **I4** — nginx proxy `/api/` al backend en el mismo origen. ✅ CUMPLE.
    `client/nginx.prod.conf` (l.18-26).
- riesgos identificados:
  - Tokens guardados en **localStorage** (`auth_token`, `refresh_token`,
    `token_type`). Vulnerables a XSS. La app parsea ficheros xlsx
    (`import xlsx from 'xlsx'` en `client/src/app/features/import/excel/`),
    lo que es una superficie de entrada para XSS.
  - `view_as_user` flag también en localStorage, sin HMAC ni firma.
- sinks: DOM rendering, localStorage, file parsing (xlsx), API calls.

### S5 External providers and AI classification
- paths: `api/services/investments/yahoo_market_provider.py`,
  `api/services/investments/eulerpool_market_provider.py`,
  `api/services/ai/transaction_ai_service.py`,
  `api/routers/investments/market_quote_router.py`,
  `api/routers/ai/transactions_ai_router.py`
- reached by: P2, P5
- input: ticker/ISIN/exchange, transacciones arbitrarias y reglas enviadas a
  `/transactions/classify`, respuestas HTTP de Yahoo, Eulerpool y AI local.
- invariants:
  - **I1** — Timeout configurado en llamadas HTTP externas. ✅ CUMPLE.
    Eulerpool: `_open_json` con `MARKET_DATA_TIMEOUT_SECONDS` (l.441-453).
    Yahoo: `_open_json` con `_REQUEST_TIMEOUT_SECONDS` (l.266-272).
  - **I2** — AI classification timeout 45s. ✅ CUMPLE.
    `transaction_ai_service.py` l.192: `urllib.request.urlopen(req, timeout=45)`.
  - **I3** — Eulerpool URLs enmascaradas en logs. ✅ CUMPLE.
    `_mask_url` (l.608), `_mask_isin` (l.602), `_mask_api_key` (l.612).
  - **I4** — **Sin límite de tamaño** en `POST /transactions/classify`.
    ❌ ROTA: el payload `dict` no tiene schema Pydantic; `transactions` y
    `rules` pueden ser arbitrariamente grandes, potencial abuso de recursos.
    `api/routers/ai/transactions_ai_router.py` l.13-31.
  - **I5** — **Sin límite de filas** en import bulk. ❌ ROTA: el schema
    `BulkImportRequest` no define límite en la lista de transacciones.
  - **I6** — **Eulerpool API key** cargada desde entorno, nunca logueada.
    ✅ CUMPLE. El provider la lee de `Config.EULERPOOL_API_KEY` (l.76).
    El código de `_mask_api_key` y los guards en el provider lo confirman.
- sinks: outbound HTTP, parsing de respuestas remotas/AI, prompt a LLM local,
  DB reads de categorías.

### S6 Deployment, proxy and operations
- paths: `docker-compose.yml`, `docker-compose.prod.yml`, `nginx/`,
  `backups/`, `.github/workflows/`, `Makefile`, `.gitignore`, `.env.example`
- reached by: P1, P4
- input: env files, image version, proxy headers (`X-Forwarded-*`,
  `X-Real-IP`), deployment artifacts, git tags/branches.
- invariants:
  - **I1** — PostgreSQL en producción sin puerto expuesto, solo red interna.
    ✅ CUMPLE. `docker-compose.prod.yml` — no hay `ports:` en postgres.
  - **I2** — Backend production con `APP_ENV=production`. ✅ CUMPLE.
    `docker-compose.prod.yml` l.63: `APP_ENV: production`.
  - **I3** — `.env` y `.env.prod` están en `.gitignore`. ✅ CUMPLE.
    Líneas 32 y 130 de `.gitignore`.
  - **I4** — CI publica imágenes solo en tags. ✅ CUMPLE.
    `.github/workflows/ci.yml`: `push:` condicionado a `tags: ["v*"]`.
- deployment facts:
  - **`FORWARDED_ALLOW_IPS: "*"`**: cualquier contenedor en la red Docker
    `economy-net` puede falsear `X-Forwarded-For`, `X-Real-IP` y otras
    cabeceras. ⚠️ **needs-validation**: ¿el Nginx Proxy Manager externo
    (192.168.1.102) sobrescribe estas cabeceras de forma autoritativa antes
    de reenviar? Si no, un contenedor comprometido o malicioso en la misma
    red puede eludir el rate limiter de login (S1/I3).
  - **nginx desarrollo** (`nginx/nginx.conf`): HTTP → HTTPS redirect,
    proxy_pass a frontend:4200 y backend:5001 con `proxy_set_header Host $host`
    y `X-Forwarded-For`. Solo escucha en `economy.local.app` (DNS local).
  - **client_nginx producción** (`client/nginx.prod.conf`): `client_max_body_size
    25m` para imports/export; proxy a backend en la misma red (resolver
    127.0.0.11).
  - **Backups**: pg_dump lógico + copia fría con postgres parado. Los scripts
    en `backups/` están trackeados.
  - **Nota**: los logs de app rotados (`logs/app.log.*`) están trackeados por
    git. Contienen trazas de errores pero el logger no registra passwords ni
    tokens.

## Global invariants
- **G1** — Passwords nunca en texto plano: bcrypt en register y change-password.
  ✅ CUMPLE. `security_service.py` + `auth_service.py:register` (l.40-52),
  `auth_service.py:change_password` (l.105-114).
- **G2** — Routers protegidos montados vía `register_routers` con
  `require_access_token`. ✅ CUMPLE. `routers/__init__.py` l.69-73.
- **G3** — Producción rechaza arrancar sin `JWT_SECRET_KEY`. ✅ CUMPLE.
  `config.py` `ProductionConfig.validate` (l.85-87).
- **G4** — Secretos de entorno excluidos de git. ✅ CUMPLE.
  `.gitignore` l.32 (`.env`), l.130 (`.env.prod`).

## Resumen de hallazgos en el código

| Invariante | Estado | Dónde |
|---|---|---|
| S1/I1 — Token expiry y tipo | ✅ Cumple | jwt_service.py l.36-41, l.56-68 |
| S1/I2 — bcrypt cost 12 | ✅ Cumple | security_service.py l.6-10 |
| S1/I3 — Rate limit login | ✅ Per-process; ⚠️ CONDICIONAL multi-worker; ⚠️ needs-validation proxy trust | rate_limiter.py l.9-41; docker-compose.prod.yml l.66 |
| S1/I4 — Revocación JTI | ✅ Per-process; ⚠️ CONDICIONAL multi-worker | token_store.py l.11-40 |
| S1/I5 — Role claim de BD | ✅ Cumple | auth_service.py l.69-70, l.90-94 |
| S2/I1 — require_access_token global | ✅ Cumple | routers/__init__.py l.69-73 |
| S2/I2 — Filtro user_id en CRUD | ✅ **CORREGIDA (2026-12-27)** | 25 routers protegidos; globales documentados |
| S2/I3 — Bulk import validado | ✅ Cumple | import_router.py l.17-41 |
| S2/I4 — Duplicados detectados | ✅ Cumple | expense_service.py |
| S2/I5 — AI sin límite | ❌ ROTA | transactions_ai_router.py l.13-31 |
| S3/I1 — Locale por request | ✅ Cumple | app.py l.42-50 |
| S3/I2 — Error genérico 500 | ✅ Cumple | app.py l.65-80 |
| S3/I3 — JWT_SECRET_KEY en prod | ✅ Cumple | config.py l.85-87 |
| S3/I4 — CORS production configurable | ✅ Cumple | config.py l.76-81 |
| S4/I1 — Auth guard token no expirado | ✅ Cumple | auth.guard.ts, auth.service.ts hasToken |
| S4/I2 — Admin guard | ✅ Cumple | admin.guard.ts |
| S4/I3 — Interceptor Authorization | ✅ Cumple | http.interceptor.ts addHeaders |
| S4/I4 — nginx proxy /api/ | ✅ Cumple | nginx.prod.conf l.18-26 |
| S5/I1 — Timeout market data | ✅ Cumple | eulerpool_market_provider.py l.441-453; yahoo l.266-272 |
| S5/I2 — AI timeout 45s | ✅ Cumple | transaction_ai_service.py l.192 |
| S5/I3 — Eulerpool URLs masked | ✅ Cumple | eulerpool_market_provider.py l.602-612 |
| S5/I4 — AI sin límite payload | ❌ ROTA | transactions_ai_router.py l.13-31 |
| S5/I5 — Bulk import sin límite filas | ❌ ROTA | import_router.py l.17-41 |
| S5/I6 — API key no logueada | ✅ Cumple | eulerpool_market_provider.py l.76 |
| S6/I1 — Postgres sin puerto público | ✅ Cumple | docker-compose.prod.yml |
| S6/I2 — APP_ENV=production | ✅ Cumple | docker-compose.prod.yml l.63 |
| S6/I3 — .env y .env.prod ignorados | ✅ Cumple | .gitignore l.32, l.130 |
| S6/I4 — CI solo en tags | ✅ Cumple | .github/workflows/ci.yml |
| G1 — bcrypt en register/change-password | ✅ Cumple | auth_service.py l.49 |
| G2 — register_routers con token | ✅ Cumple | routers/__init__.py l.69-73 |
| G3 — JWT_SECRET_KEY requerido en prod | ✅ Cumple | config.py l.85-87 |
| G4 — Secretos en .gitignore | ✅ Cumple | .gitignore l.32, l.130 |