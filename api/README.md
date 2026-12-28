# API server

The API uses FastAPI and starts with Uvicorn on port `5001`. Its interactive
documentation is available at:

- http://localhost:5001/docs
- http://localhost:5001/redoc

The existing `/api` endpoints and their response envelope remain in place.
FastAPI validates request bodies with Pydantic and serves the OpenAPI docs.

## Personal Access Tokens (PAT) for integrations

Personal Access Tokens are the machine-to-machine credential (`pat_...`) used by
external scripts such as the investment brain. Send them as a Bearer token:

```bash
curl -s https://economy.local.app/api/analysis/ping \
  -H "Authorization: Bearer pat_..."
```

### Creating and revoking a token

Token management is **JWT-session only**; a PAT cannot create, list or revoke
tokens. Login with email/password to obtain an access JWT, then call:

```bash
curl -s -X POST https://economy.local.app/api/me/tokens \
  -H "Authorization: Bearer $JWT" \
  -H "Content-Type: application/json" \
  -d '{"name":"brain-sync","scopes":["read"],"expires_in_days":365}'
```

The raw `token` (`pat_...`) is returned **only once**. Store it outside the
repository. List tokens (`GET /api/me/tokens`, prefix/status only) and revoke
them (`DELETE /api/me/tokens/{token_id}`) also require a JWT session.

### Scope policy

PAT scopes are enforced for every login-protected endpoint:

| Scope | Allows |
|---|---|
| `read` | `GET`, `HEAD`, `OPTIONS` on protected routes |
| `write` | `POST`, `PUT`, `PATCH`, `DELETE` on protected routes |

- A token with only `read` cannot mutate data (`403`,
  `detail: AUTH_INSUFFICIENT_SCOPE`).
- A token with only `write` cannot read (`GET` also requires `read`). For full
  access create it with `scopes: ["read", "write"]`.
- Tokens with an empty scope list fail closed (`403`).
- Missing, invalid, expired or revoked tokens return `401`
  (`AUTH_TOKEN_MISSING`, `AUTH_TOKEN_INVALID`, `AUTH_TOKEN_EXPIRED`,
  `AUTH_TOKEN_REVOKED`, `USER_INACTIVE`).
- PATs always act with role `user` for their owner: they only see the owner's
  records (unless an endpoint is documented as global) and cannot call
  admin-only routes such as `GET/POST /api/users`,
  `POST /api/users/{id}/password/reset`.
- `GET /api/analysis/*`, `POST /api/me/tokens*` and
  `POST /api/auth/change-password` are special cases:
  - `/api/analysis/ping` and `/api/analysis/snapshot` accept **only** a PAT
    (require `read`).
  - `/api/me/tokens` and `/api/auth/change-password` require a JWT session;
    PATs get `403 AUTH_JWT_REQUIRED`.
- `GET /api/auth/me` accepts a PAT with `read`.

### Endpoints required by the investment brain

The brain at `/mnt/SRC/00-Inversiones/` (`99-Sistema/scripts/fetch_snapshot.py`)
uses a PAT with scope `read`. The primary call is now the single read-only
snapshot bundle:

```bash
curl -s "https://economy.local.app/api/analysis/snapshot?refresh=false" \
  -H "Authorization: Bearer pat_..."
```

Response `response` keys:

| Key | Content |
|---|---|
| `generated_at` | UTC timestamp of the snapshot |
| `scope` | `all` for an administrator-owned PAT, `own` otherwise |
| `owner_user_id` | Token owner's user id |
| `currency` | Base currency (`EUR`) |
| `wealth_summary` | Totals, owners and account rows |
| `wealth_analysis` | Allocation by class and per-holder detail (`holders`) |
| `positions` | Positions list + totals |

If the PAT owner has role `administrator` in the database, `/analysis/snapshot`
returns all owners/accounts so the brain can build **Miguel, Silvia and Carla**
in one call (same read view as an admin JWT, but read-only). For any other PAT
owner it only returns that owner's data. It has no administrative write power.

| Method | Endpoint | Purpose | Implemented in |
|---|---|---|---|
| `GET` | `/api/analysis/snapshot?refresh=false` | **Primary brain snapshot** (all three personas) | `routers/analysis/portfolio_router.py::snapshot` |
| `GET` | `/api/analysis/ping` | Optional PAT smoke test | `routers/analysis/portfolio_router.py::ping` |
| `GET` | `/api/summary/wealth` | Totals and owners (owner-scoped for PAT) | `routers/summaries/summary_router.py::get_wealth_summary` |
| `GET` | `/api/summary/wealth-analysis` | Allocation and holders (owner-scoped for PAT) | `routers/summaries/summary_router.py::get_wealth_analysis` |
| `GET` | `/api/positions` | Positions (owner-scoped for PAT; `refresh=true` fetches quotes) | `routers/investments/position_router.py::list_positions` |
| `GET` | `/api/market/quotes?isins=...&refresh=true` | Quotes by ISIN/ticker | `routers/investments/market_quote_router.py::get_quotes` |

Implementation map for the snapshot bundle:

- Auth/scope: `routers/analysis/portfolio_router.py::snapshot` depends on
  `services/auth/api_token_dependency.py::require_api_token`; scope policy in
  `services/auth/pat_scopes.py` (`read` required for GET).
- Data services: `services/summaries/wealth_summary_service.py::WealthSummaryService.get_summary`,
  `services/summaries/wealth_analysis_service.py::WealthAnalysisService.get_analysis`,
  `services/investments/position_service.py::PositionService.list_positions`.
- Brain client: `/mnt/SRC/00-Inversiones/99-Sistema/scripts/fetch_snapshot.py`
  (`fetch_snapshot_bundle` / `fetch_all`) calls `/api/analysis/snapshot`, reads
  credentials from `/mnt/SRC/00-Inversiones/.env` (`ECONOMY_API_TOKEN`,
  `ECONOMY_API_URL`, `ECONOMY_VERIFY_SSL`) and writes
  `00-Snapshot/snapshot_YYYY-MM-DD.json`, `99-Sistema/data/initial_facts.json`,
  `99-Sistema/data/instrument-registry.json` and the three
  `01-Personas/{Miguel,Silvia,Carla}/datos-iniciales.md` files.
- Brain commands: `make snapshot`, `make snapshot-dry-run`,
  `make snapshot-refresh` from `/mnt/SRC/00-Inversiones/`.

The older split endpoints (`/summary/wealth`, `/summary/wealth-analysis`,
`/positions`, `/market/quotes`) remain available and `fetch_snapshot.py` keeps
them as a fallback if `/analysis/snapshot` returns 404. Configure the token in
the brain environment (for example `.env`, copied from `.env.snapshot`) as
`ECONOMY_API_TOKEN=pat_...` with `scopes: ["read"]`.

Other useful read-only endpoints for the brain (all work with the same
`read` PAT): `GET /api/accounts`, `/api/accounts/{id_account}`,
`/api/accounts/{id_account}/balance-history`, `/api/investments`,
`/api/investments/{id}`, `/api/investments/dashboard`,
`/api/investments/{investment_id}/history`, `/api/investments/instruments`,
`/api/investments/{investment_id}/instruments`, `/api/investment_logs`,
`/api/investment_logs/{id}`, `/api/instruments`, `/api/instruments/{id}`,
`/api/instruments/search`, `/api/positions/{investment_id}`,
`/api/market/quotes`, `/api/market/search`,
`/api/market/instruments/{instrument_id}/history`,
`/api/market/instruments/{instrument_id}/daily-closes`, `/api/summary`,
`/api/summary/{today,week,month,year}`, `/api/summary/wealth`,
`/api/summary/wealth-analysis`, `/api/transfers`, `/api/savings`,
`/api/savings/{saving_id}`, `/api/cards`, `/api/cards/{card_id}`,
`/api/expenses`, `/api/expenses/{expense_id}`, `/api/expenses/user/{user_id}`,
`/api/incomes`, `/api/incomes/{id}`, `/api/households`, `/api/households/{id}`,
`/api/household_members`, `/api/household_members/{id}`,
`/api/banks`, `/api/banks/{id}`, `/api/sources`, `/api/sources/{source_id}`,
`/api/sources/suggest`, `/api/category_rules`, `/api/category_rules/{id}`,
`/api/category_rules/by_type/{transaction_type}`, `/api/source_rules`,
`/api/source_rules/{id}`, `/api/source_rules/by_type/{transaction_type}`,
`/api/import-origins`, `/api/import-origins/{origin_id}`,
`/api/import-profiles`, `/api/import-profiles/{profile_id}`,
`/api/expenses_categories`, `/api/expenses_categories/{id}`,
`/api/income_categories`, `/api/income_categories/{id}`,
`/api/investment_categories`, `/api/investment_categories/{id}`,
`/api/meta/{account,bank,card,expense,expense-category,household,household-member,import-origin,import-origins,import-profile,income,income-category,instrument,investment,investment-category,investment-log,saving,source,source_rule}`,
`/api/users/{user_id}` (own user only), `/api/auth/me`,
`/api/core/db-info`.

Mutating endpoints (`POST`, `PUT`, `PATCH`, `DELETE`) on the protected CRUD
routers remain available only to tokens that include the `write` scope. Keep
the brain token read-only (`scopes: ["read"]`) and create a separate token if a
script ever needs writes.

### Security notes

- PATs are stored only as HMAC-SHA256 hashes (peppered with
  `API_TOKEN_PEPPER`); the raw token is never stored or logged.
- `last_used_at` is updated on successful authentication. Revocation is
  immediate (`revoked_at`).
- PATs are isolated to their owner's data by the same ownership filters as JWT
  requests; they never inherit the administrator role for admin-only routes.
  The single documented exception is the read-only aggregate
  `GET /api/analysis/snapshot`, which returns all owners only when the token
  owner is an administrator in the database (needed for the family brain
  snapshot); it cannot mutate data.
- The composition endpoints (`investment_composition_router`) exist in code
  but are not mounted in the current app, so they are not reachable.

## Localized response messages

Responses keep `response` (data or the legacy error code) and `details`
(localized text for older clients). `message` is the stable translation key
for the web client. Depending on the response, `message_params` supplies
interpolation values and `validation` supplies entries with `field` and
`message` keys. HTTP 204 responses still have no body. Do not send exception
strings or request values as message keys or interpolation values.

The API uses `?lang=` when supplied, then `Accept-Language`. After changing
the `.po` catalogs, regenerate the web assets from the repository root with
the API Python environment:

```bash
python api/scripts/sync_web_i18n.py
python api/scripts/sync_web_i18n.py --check
```

# Documentation

[Pydantic and SqlAlchemi](https://medium.com/@melthaw/using-pydantic-for-data-validation-with-sqlalchemy-b15e4497cfb4)

for babel



1️⃣ Extraer

```python
pybabel extract -F babel.cfg -o messages.pot .
```

✔ Se crea/actualiza:

/api/messages.pot

2️⃣ Actualizar idiomas

```python
pybabel update -i messages.pot -d i18n
```

✔ Actualiza:

/api/i18n/en/LC_MESSAGES/messages.po
/api/i18n/es/LC_MESSAGES/messages.po

Crea los mo
pybabel compile -d /home/miguel/src/economy/api/i18n


```python
pybabel compile -d /home/miguel/src/economy/api/i18n
pybabel extract -F babel.cfg -o messages.pot .
pybabel update -i messages.pot -d i18n
```

## Solo la pimera vez.

```python
pybabel init -i messages.pot -d translations -l en
pybabel init -i messages.pot -d translations -l es
```

```python
pybabel init -i messages.pot -d /home/miguel/src/economy/api/i18n -l en
pybabel init -i messages.pot -d /home/miguel/src/economy/api/i18n -l es
```

# Compile to view the text modifications

```python
pybabel compile -d /home/miguel/src/economy/api/i18n
```




# ALEMBIC

```

for alembic cuando no hay base  de datos

```python
 alembic init alembic
 alembic revision --autogenerate -m "Name nullable-false"
 alembic upgrade head
```

 # Upgrade to the latest revision

```python
alembic upgrade head
```

# Upgrade to a specific revision
```python
alembic upgrade <revision_id>
```

# Check current revision

```python
alembic current
```

# Downgrade to a specific revision

```python
alembic downgrade <revision_id>
```

# Pydantic

https://stackoverflow.com/questions/67699451/make-every-field-as-optional-with-pydantic


# UV VENV

```python

ºuv venv /home/miguel/venvs/economy-env --python 3.13.7

source /home/miguel/venvs/economy-env/bin/activate

uv sync --active

source .venv/bin/activate
```

Start the API locally from this directory with:

```bash
uvicorn app:app --host 0.0.0.0 --port 5001 --reload
```

Configure the PostgreSQL connection through the environment variables described
in the project configuration.

No funciona bien el uv en nfs ni samba o no lo he conseguido arreglar


```python
uv pip compile pyproject.toml --output-file requirements.txt  
```

Con Docker

```python
docker build -t economy-api-dev .
docker run --rm -p 5001:5001 --env-file .env economy-api-dev
```

# Estructura y patrones.

- Definir contratos formales

- Aplicar Interface Segregation Principle (ISP)

- Aplicar Dependency Inversion Principle (DIP)

- Aplicar Single Responsibility Principle (SRP)

- Aplicar inyección de dependencias (Dependency Injection)



También existen dos tipos de objetos de datos:

Schemas (Pydantic) → Models (SQLAlchemy) → Database


---

# Estructura de carpetas relevante

routers/
user_router.py

services/
core/

interfaces.py

base_service.py

users/
user_service.py

repositories/

core/
base_repository.py

users/
user_repository.py

models/
user.py

schemas/users/
user_schema.py


---

# 1. interfaces.py

Archivo:



Define **interfaces de servicio**.

Ejemplo:

```python
class IReadService(ABC, Generic[TRead]):

    @abstractmethod
    def get_by_id(self, id: int) -> Optional[TRead]:
        pass

``` 

Estas interfaces definen el contrato que debe cumplir un servicio.

Todo CRUD Service debe tener:
- create
- get_by_id
- get_all
- update
- delete
- search
- count

ISP (Interface Segregation Principle)

Un cliente puede depender solo de lo que usa.

Un servicio de reporting podría usar solo:

- IReadService
- ISearchService

sin depender de:

- create
- update
- delete

# 2. base_service.py

services/core/base_service.py

```python
class BaseService(
    ICRUDService[ReadT, CreateT, UpdateT],
    Generic[ModelT, ReadT, CreateT, UpdateT]
):

``` 

BaseService:

Implementa la interfaz ICRUDService

Usa generics para poder reutilizarse con cualquier modelo.

Ejemplo de uso:

- UserService
- ProductService
- OrderService

 ## Constructor de BaseService

```python
def __init__(
    self,
    db: Session,
    model: Type[ModelT],
    repository: Any,
    read_schema: Type[ReadT]
):
``` 

**Aquí se inyectan dependencias.**

- db
- model
- repository
- read_schema

Ejemplo:

```python
  db = Session
  model = User
  repository = UserRepository
  read_schema = UserRead
```

# 3. user_service.py


```python
class UserService(BaseService[User, UserRead, UserCreate, UserUpdate]):
``` 

UserService HEREDA de BaseService

Por tanto ya tiene **implementado**:

- create
- get_by_id
- get_all
- update
- delete
- search
- count

Inyección de dependencias en UserService

```python
def __init__(self, db: Session):
    super().__init__(
        db=db,
        model=User,
        repository=UserRepository(db),
        read_schema=UserRead
    )
``` 

Aquí ocurre la inyección de dependencias.

Se inyecta:
- db session
- repository
- model
- schema

Sobreescritura de métodos

UserService puede añadir lógica de negocio.

def create(self, data: UserCreate) -> UserRead:

Luego se delega al BaseService.

```python
return super().create(data)
``` 

# 4. user_repository.py

habla con la base de datos. Aquí viven las consultas SQLAlchemy.

```python
def find_by_dni(self, dni: str):
    stmt = self._base_query().where(User.dni == dni)
    return self.db.execute(stmt).scalar_one_or_none()
```

- queries
- persistencia
- transacciones

# 5. base_repository.py

Implementa operaciones CRUD genéricas.

- create
- get_by_id
- get_all
- update
- delete
- search
- count


# 6. user_router.py

```python
@router.post("/users")
def create_user(data: UserCreate, db: Session = Depends(get_db)):
    service = UserService(db)
    return service.create(data)
```

# Herencias dos capas.

Correcto, y es un punto importante que conviene dejar claro en la documentación.
En tu arquitectura hay dos jerarquías de herencia principales:

1️⃣ Services

2️⃣ Repositories


# Herencia en la capa Repository

Los repositories siguen una estructura similar a los services:  
existe una **clase base genérica** que implementa operaciones comunes y luego cada entidad tiene su repository específico.


Esto significa que UserRepository ya tiene todas las operaciones CRUD implementadas por BaseRepository.

Relación entre Service y Repository

El service usa el repository para acceder a los datos.

class UserService(BaseService[User, UserRead, UserCreate, UserUpdate]):

```python
    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=User,
            repository=UserRepository(db),
            read_schema=UserRead
        )
```
Aquí ocurre una inyección de dependencias.

- db
- repository
- model
- schema

Resumen de herencia
### Services

ICRUDService (interface) <- BaseService (class) <- UserService (class)

### Repositories

BaseRepository <- UserRepository (class) 



# Ruta peticiones

## Petición del frontend

```bash
POST /users
GET /users/1
```

Router --> UserService --> BaseService --> UserRepository --> BaseRepository --> SQLAlchemy --> Database
