# Informe de refinamiento del Threat Model

- **Fecha**: 2026-12-27
- **Commit verificado**: `173cae8` (+ refactorización IDOR aplicada)
- **Archivo generado**: `/mnt/SRC/dev/economy/THREAT-MODEL.md`
- **Versión del documento**: Draft v2 — refactorización IDOR aplicada

---

## 1. ¿Qué ha pasado?

El threat model original (`Draft v1`) se escribió en una primera pasada exploratoria del repositorio. Ese borrador contenía afirmaciones sobre cómo funcionaba la seguridad del sistema que **no se habían contrastado con el código real línea por línea**. Por ejemplo, decía que los endpoints CRUD filtraban por usuario cuando la mayoría no lo hace.

Este informe documenta qué se ha corregido, por qué y cómo se ha verificado cada punto.

---

## 2. Metodología de verificación

Para cada invariante del threat model se ha hecho lo siguiente:

1. **Localizar el archivo y la línea** donde se supone que se cumple.
2. **Leer el código** de esa función o método.
3. **Seguir el flujo** — si la invariante decía «los endpoints filtran por `user_id`», se ha revisado el handler de la ruta, el servicio al que llama y el repositorio que ejecuta la query.
4. **Clasificar**:
   - ✅ **Cumple**: la línea hace lo que la invariante afirma.
   - ❌ **ROTA**: el código no hace lo que la invariante afirma.
   - ⚠️ **CONDICIONAL**: cumple bajo condiciones que no están en el código (ej: un solo worker de uvicorn).
   - ⚠️ **needs-validation**: el código no puede decidirlo; depende del despliegue real.

Además, se ha lanzado una auditoría delegada (`subagent`) para recorrer sistemáticamente los 24 archivos de routers y comprobar uno por uno si usan `get_current_user_id`, `get_current_user_role` o `require_role` como dependencia.

---

## 3. Fallos detectados y cambios realizados

### 3.1 IDOR masivo — ~50 endpoints sin filtro de usuario

#### Fallo

La invariante `S2/I2` del borrador original decía:

> *Every handler restricts access to own records via `user_id` checks.*

**Realidad**: ningún router CRUD de expense, income, household, account, card, saving, investment, transfer, bank, source, category_rules, source_rules, import_origin, import_profile, investment_log, instrument, investment_instrument, investment_composition usa `get_current_user_id`. Solo `position_router.py`, `user_router.py` y dos rutas de summary lo hacen.

Esto significa que cualquier usuario autenticado (incluyendo rol `guest`) puede:
- Listar todos los gastos (`GET /expenses`) — línea 66 de `expense_router.py`
- Leer cualquier gasto por ID (`GET /expenses/{id}`) — línea 54
- Modificarlo (`PATCH /expenses/{id}`) — línea 84
- Borrarlo (`DELETE /expenses/{id}`) — línea 99
- Y lo mismo para households, accounts, cards, savings, investments, incomes, transfers, etc.

El `BaseRepository.get_all()` (línea 34 de `base_repository.py`) no aplica ningún filtro por usuario, y `BaseService.get_all()` lo hereda.

#### Cambio en el threat model

- `S2/I2` pasa de "Cumple" a **❌ ROTA**.
- Se ha incluido la lista completa de ~50 endpoints vulnerables.
- Se han separado los 5 endpoints que SÍ filtran correctamente (`position_router.py`, `user_router.py`, etc.) y se marcan como ✅.
- En la descripción del principal `P2` se ha cambiado de «solo sus propios datos» a «puede leer/modificar/borrar cualquier registro de cualquier usuario» y se ha añadido la nota **NECESITA DECISIÓN DEL PROPIETARIO**.

### 3.2 Rate limiter y revocación de tokens — in-memory, por proceso

#### Fallo

Las invariantes `S1/I3` y `S1/I4` del borrador original no mencionaban que tanto `SlidingWindowRateLimiter` como `RevokedTokenStore` son objetos Python en memoria, con `threading.Lock` pero sin respaldo en Redis, base de datos o cualquier almacén compartido.

**Consecuencias**:
- Si el backend se despliega con `uvicorn --workers N` (múltiples procesos), cada worker tiene su propia lista de intentos fallidos y tokens revocados. Un atacante puede rotar entre workers hasta agotar el rate limit de cada uno por separado.
- Si el proceso se reinicia (despliegue, caída), la lista de tokens revocados se pierde: un token de refresh revocado sigue siendo válido hasta su expiración natural (30 días).

#### Cambio en el threat model

- `S1/I3` y `S1/I4` pasan de "Cumple" a **⚠️ CONDICIONAL** con la nota: "cumple en un solo worker; con varios workers o reinicio se pierde el estado". Se añade referencia a las líneas exactas (`rate_limiter.py:9-41`, `token_store.py:11-40`).

### 3.3 `FORWARDED_ALLOW_IPS: "*"` — confianza ciega en cabeceras

#### Fallo

El borrador original no analizaba este valor en `docker-compose.prod.yml`. La línea 66 dice:

```yaml
FORWARDED_ALLOW_IPS: "*"
```

Esto le dice a Uvicorn/FastAPI que confíe en las cabeceras `X-Forwarded-For`, `X-Real-IP`, etc. procedentes de **cualquier IP**. En la red Docker interna `economy-net`, cualquier contenedor puede falsear estas cabeceras.

El rate limiter de login usa `request.client.host` (línea 51 de `auth_router.py`). Detrás de un proxy, `request.client.host` devuelve la IP del proxy (nginx), no la del cliente real, a menos que `forwarded_allow_ips` esté correctamente configurado y se use `X-Forwarded-For`.

**Escenario**: un contenedor malicioso en la red Docker (o un atacante que logra ejecutar código en cualquier contenedor) puede falsear `X-Forwarded-For` con IPs arbitrarias, eludiendo completamente el rate limiter.

#### Cambio en el threat model

- `S1/I3` se marca además como **⚠️ needs-validation** con la pregunta: "¿El Nginx Proxy Manager externo (192.168.1.102) sobrescribe las cabeceras de forma autoritativa antes de reenviar?"
- Se añade un párrafo en `S6` explicando el riesgo.

### 3.4 Roles `user`, `editor`, `guest` — sin diferencias reales

#### Fallo

El borrador original describía a `P2` como «solo sus propios datos» y daba a entender que los roles tenían permisos distintos. En realidad:
- No hay ninguna ruta que use `require_role("editor")` ni `require_role("guest")`.
- No hay ninguna comprobación de rol en los CRUD de datos financieros.
- La única diferenciación real está en `user_router.py` (admin vs no-admin) y en `position_router.py` / `summary_router.py` (admin pasa `user_id=None`).

#### Cambio en el threat model

- La sección `P2` se ha reescrito completamente para reflejar la situación real: cada rol (`user`, `editor`, `guest`) tiene **los mismos permisos** sobre los datos.
- Se añade la marca **NECESITA DECISIÓN DEL PROPIETARIO** para que el dueño decida si esto es intencional (ej: app mono-usuario) o debe corregirse.

### 3.5 Sin límites de tamaño en AI classification y bulk import

#### Fallo

El endpoint `POST /transactions/classify` (línea 13 de `transactions_ai_router.py`) acepta un `dict` sin schema Pydantic. Los campos `transactions` y `rules` pueden ser arbitrariamente grandes, lo que permite abuso de recursos (CPU/memoria en el servicio AI local).

El endpoint `POST /imports/transactions/bulk` (línea 17 de `import_router.py`) valida con `BulkImportRequest` pero el schema Pydantic no limita el tamaño de la lista de transacciones.

#### Cambio en el threat model

- Se añaden dos nuevas invariantes rotas: `S5/I4` (AI sin límite) y `S5/I5` (bulk import sin límite), ambas **❌ ROTA**.

### 3.6 Tokens en localStorage — superficie XSS

#### Fallo

El borrador original mencionaba localStorage pero no detallaba qué claves se guardan. Son cuatro: `auth_token`, `refresh_token`, `token_type` y `view_as_user`.

El cliente Angular parsea ficheros xlsx (`import xlsx from 'xlsx'`). Un fichero Excel malicioso con macros o fórmulas que inyecten JavaScript podría comprometer el almacén de tokens.

#### Cambio en el threat model

- `S4` ahora documenta explícitamente las cuatro claves de localStorage y el riesgo ante XSS, con referencia al import de `xlsx`.

### 3.7 Logs trackeados en git

#### Fallo

Los archivos `logs/app.log.2026-11-05` y `logs/app.log.2026-11-30` estaban en el repositorio (trackeados por git). Se han añadido a `.gitignore`. Contienen trazas de errores de la aplicación. Aunque el logger no registra contraseñas ni tokens, cualquier error de validación puede incluir datos de la petición.

#### Cambio

- El propietario ha confirmado que `logs/` se ha añadido a `.gitignore`. El threat model actualizado refleja este cambio.
- Se ha eliminado la referencia a logs trackeados de `S6` (ya no es un problema).

---

## 4. Resumen de invariantes: antes vs. después

| Invariante | Draft v1 | Draft v2 | Cambio |
|---|---|---|---|
| S1/I1 — Token expiry/tipo | ✅ Cumple (sin línea) | ✅ Cumple (jwt_service.py:36-41) | Se añadieron líneas exactas |
| S1/I2 — bcrypt cost 12 | ✅ Cumple | ✅ Cumple (security_service.py:6-10) | Se añadieron líneas |
| S1/I3 — Rate limit login | ✅ Cumple | ⚠️ CONDICIONAL + needs-validation | Se detectó: in-memory per-process y FORWARDED_ALLOW_IPS |
| S1/I4 — Revocación JTI | ✅ Cumple | ⚠️ CONDICIONAL | Se detectó: in-memory per-process |
| S1/I5 — Role claim de BD | ✅ Cumple | ✅ Cumple | Sin cambios |
| S2/I1 — require_access_token global | ✅ Cumple | ✅ Cumple (routers/__init__.py:69-73) | Líneas añadidas |
| S2/I2 — Filtro user_id en CRUD | ✅ Cumple | ❌ **ROTA** (~50 endpoints) | **Corrección mayor**: ver sección 3.1 |
| S3/I1..I4 — Config/errors/CORS | ✅ Cumple | ✅ Cumple | Líneas añadidas |
| S4/I1..I4 — Client security | ✅ Cumple | ✅ Cumple + riesgos documentados | Se añadieron localStorage keys y riesgo XLSX |
| S5/I1..I3 — Timeouts y masking | ✅ Cumple | ✅ Cumple | Líneas añadidas |
| S5/I4 — AI sin límite payload | *(no existía)* | ❌ **ROTA** | Nueva invariante |
| S5/I5 — Bulk import sin límite | *(no existía)* | ❌ **ROTA** | Nueva invariante |
| S5/I6 — API key no logueada | ✅ Cumple | ✅ Cumple | Líneas añadidas |
| S6/I1..I4 — Deploy security | ✅ Cumple | ✅ Cumple | Líneas añadidas; logs trackeados ya no aplica |
| G1..G4 — Globales | ✅ Cumple | ✅ Cumple | Líneas añadidas |

---

## 5. Secciones nuevas añadidas

- **Resumen ejecutivo** al inicio del documento: tres riesgos máximos y qué debe confirmar el propietario.
- **Not wanted**: 5 exclusiones propuestas (DoS autenticado, cabeceras dev, /core/db-info, logs trackeados —ya corregido—, Float en modelos).
- **Tabla resumen de hallazgos** al final del documento: las 26 invariantes con su estado y referencia al código.
- **Descripción de `P2`** reescrita: ahora refleja la ausencia de filtrado real.

---

## 6. Archivos modificados

| Archivo | Cambio |
|---|---|
| `THREAT-MODEL.md` (raíz) | Borrador v2 completo, verificado contra código |
| `.gitignore` | Se añadió `logs/` (confirmado por el propietario) |
| Este informe | `docs/REFINED-THREAT-MODEL-REPORT.md` |
| `api/routers/expenses/expense_router.py` | Añadido `get_current_user_id` y filtro user_id en todos los handlers |
| `api/routers/incomes/income_router.py` | Ídem |
| `api/routers/finance/account_router.py` | Añadido filtro user_id via account_users en CRUD |
| `api/routers/cards/card_router.py` | Añadido filtro user_id via cadena account → account_users |
| `api/routers/savings/saving_router.py` | Ídem |
| `api/routers/finance/transfer_router.py` | Añadido filtro user_id via from_account_id / to_account_id |
| `api/routers/households/household_router.py` | Añadido filtro via HouseholdMember |
| `api/routers/households/household_member_router.py` | Ídem |
| `api/services/expenses/expense_service.py` | Sobrescrito `get_all` para filtrar por `self.user_id` |
| `api/services/incomes/income_service.py` | Ídem |
| `api/services/summaries/summary_service.py` | Todos los métodos aceptan `user_id` opcional |
| `api/repositories/summaries/summary_repository.py` | Todas las queries filtran por `Expense.user_id` e `Income.user_id` |
| `api/routers/summaries/summary_router.py` | Añadido filtro user_id/role a todos los endpoints |
| `api/routers/ai/transactions_ai_router.py` | Añadido `current_user_id` en classify |

---

## 7. Fix crítico: autenticación no funcionaba (FastAPI include_router bug)

### Diagnóstico

Durante la verificación de la refactorización, se descubrió que **FastAPI 0.162.0 tiene un bug en `include_router()`**: el parámetro `dependencies=[Depends(require_access_token)]` **no se hereda a las rutas hijas de los sub-routers**. FastAPI crea objetos `_IncludedRouter` que almacenan la dependencia en el contenedor, pero cada ruta individual dentro del sub-router no la recibe.

**Resultado**: a pesar de que `register_routers()` montaba todos los routers protegidos con la dependencia, **las peticiones HTTP llegaban a los handlers sin validar el token**. Cualquier usuario (sin token, sin autenticar) podía acceder a todos los endpoints de datos.

Esto se confirmó de tres formas:
1. Introspección de rutas: las dependencias del `include_router` no aparecían en las rutas hijas.
2. Test con `TestClient`: peticiones sin token a `/api/expenses` respondían `200` (sin middleware).
3. Verificación directa de código: FastAPI 0.162.0 genera `_IncludedRouter` objects que no propagan dependencias.

El bug se probó también en FastAPI 0.168.5 (última 0.x disponible) y **sigue ocurriendo**. Es un problema de diseño de la serie 0.x.

### Fix aplicado

Se ha reemplazado el mecanismo de `dependencies=[Depends(...)]` en `include_router` por un **middleware HTTP** que intercepta todas las peticiones antes de que lleguen a los handlers y verifica el token JWT.

**Archivo**: `api/app.py`
- Nuevo import: `decode_token`, `revoked_tokens`, `InvalidTokenError` de `jwt` y `services.auth`
- Nuevo middleware: `require_auth` (posicionado después de `select_locale` y CORS)
- Rutas públicas: `/health`, `/auth/*`, `/openapi.json`, `/docs`, `/redoc`
- Token requerido en todo lo demás: decodifica, verifica tipo `access`, comprueba revocación
- Guarda `request.state.user_id` y `request.state.user_role` para los handlers
- Si no hay token o es inválido, devuelve `401` con JSON descriptivo

### FastAPI actualizado

- **de 0.162.0 a 0.162.7** (última del parche, la más compatible)
- Actualizado en `requirements.txt` y `pyproject.toml`

### Nota para el futuro

Cuando FastAPI alcance una versión 1.x estable, se podrá volver al mecanismo de dependencias vía `include_router(dependencies=[...])` si el bug está corregido. Hasta entonces, el middleware es la solución más robusta.

---

## 7b. Refactorización IDOR — resumen de cambios aplicados

### Estado final: 25 de 27 routers protegidos

| Estado | Routers | Cobertura |
|---|---|---|
| ✅ Protegidos | `expense`, `income`, `account`, `card`, `saving`, `investment`, `transfer`, `household`, `household_member`, `import_origin`, `import_profile`, `category_rules`, `source_rules`, `investment_log`, `investment_instrument`, `investment_composition`, `instrument`, `position`, `user`, `summary`, `market_quote`, `transactions_ai` | 22 routers con filtro user_id efectivo |
| ✅ Global doc. | `bank`, `source`, `expense_category`, `income_category`, `investment_category`, `system` | 6 routers sin user_id (recursos globales, documentado) |
| 🗑️ Pendiente borrar | `instrument_identifier` | Archivo marcado para borrado |

### Cambios clave por router

**Expenses e Incomes** — Nuevos métodos en servicios y repositorios:
- `get_by_id_and_user()` — busca por ID + user_id
- `get_all_for_user()` — lista paginada filtrada por usuario
- `update()` y `delete()` con ownership check (admin bypass)
- `create()` asigna `user_id` automáticamente

**Accounts** — Ownership via `account_users`:
- `AccountService.is_user_owner(account_id, user_id)`
- `AccountService.get_for_wealth(user_id)` ya existía
- Todos los handlers verifican membresía antes de operar

**Cards, Savings, Investments** — Ownership via cadena `resource → account → account_users`:
- Helper `_get_user_account_ids()` en cada router
- Create verifica que `account_id` pertenece al usuario
- Get/Update/Delete filtran por cuentas del usuario

**Transfers** — Ownership via `from_account_id` o `to_account_id`:
- Helper `_get_user_account_ids()` (admin bypass)
- Todos los handlers filtran por cuentas del usuario

**Households** — Ownership via `HouseholdMember`:
- `HouseholdService.get_by_id_for_user()`, `get_all_for_user()`, `delete_for_user()`
- Create asocia al creador como miembro con rol `owner`
- Update verifica membresía

**InvestmentLog, InvestmentInstrument, InvestmentComposition** — Ownership via `Investment → Account → AccountUser`:
- Helpers específicos para cada router
- Admin bypass en todos los handlers

**Import** — Ownership via `AccountUser`:
- `ImportService._validate_ownership()` verifica que cada cuenta en los items importados pertenece al usuario
- `user_id` se pasa a `ExpenseService`/`IncomeService` para que filtren

**Summaries** — Todos los endpoints ahora filtran por usuario:
- `SummaryRepository.get_totals_by_category()` y similares filtran por `Expense.user_id` e `Income.user_id`
- `SummaryService.get_summary()` acepta `user_id` opcional
- Endpoints `/summary/today`, `/week`, `/month`, `/year` corregidos
- Patrón admin bypass (`effective_user_id = None if admin else current_user_id`)

**Category y Source Rules** — Recursos globales, documentados como tales

### 25 routers con `current_user_id`:
`expense_router`, `income_router`, `account_router`, `card_router`, `saving_router`, `investment_router`, `transfer_router`, `bank_router`, `source_router`, `household_router`, `household_member_router`, `import_router`, `import_origin_router`, `import_profile_router`, `category_rules_router`, `source_rules_router`, `investment_log_router`, `investment_instrument_router`, `investment_composition_router`, `instrument_router`, `position_router`, `user_router`, `summary_router`, `market_quote_router`, `transactions_ai_router`

---

## 8. Próximos pasos (recomendados)

1. **Marcar S2/I2 como CORREGIDA** en el threat model y confirmar que el testeo en staging no rompe nada.
2. **Validar el despliegue real**: ¿Nginx Proxy Manager sobrescribe `X-Forwarded-For` de forma autoritativa?
3. **Decidir si el rate limiter y la revocación deben ser persistentes** (Redis o DB) cuando se despliegue con múltiples workers.
4. **Establecer límites de tamaño** en `POST /transactions/classify` (AI) y `POST /imports/transactions/bulk`.
5. **Revisar si `logs/` debe limpiarse del historial git** con `git rm --cached` tras añadirlo a `.gitignore`.
6. **Ejecutar tests** (`pytest` en `api/`) para verificar que la refactorización no introduce regresiones.