# Plan de integración: Brain de inversiones ↔ App Economy

## 0. Diagnóstico de seguridad (crítico)

### 0.1 Estado actual de la API

```bash
# Routers SIN autenticación (acceso público a datos personales):
investments/*          → carteras, ISIN, precios de coste
expenses/*             → gastos personales categorizados
incomes/*              → ingresos personales
finance/*              → cuentas, bancos, saldos, traspasos
imports/*              → perfiles de importación

# Routers CON autenticación:
position_router.py     → cartera con precios de mercado (gracias a Fase 1 del refactor)
market_quote_router.py → quotes de mercado
expense_router.py      → CRUD de gastos (POST/PATCH/DELETE)
summary_router.py      → resúmenes
user_router.py         → usuarios
```

**La mayoría de los datos personales (gastos, ingresos, saldos bancarios, carteras) están servidos sin autenticación.** Cualquiera con acceso a la red interna puede leerlos. Esto no es aceptable para un plan que expone estos datos a un brain externo.

### 0.2 Mecanismo de autenticación existente

- **JWT** con access token (15 min) + refresh token (30 días).
- **Login** con email + contraseña, rate-limited (5 intentos/5 min).
- **Middleware**: `get_current_user_id` y `require_access_token` como dependencias FastAPI.
- Los routers seguros usan `Depends(get_current_user_id)` en cada endpoint.
- Nginx no añade autenticación (solo proxy HTTPS).

### 0.3 Requisito para el brain

El brain necesita una **credencial de larga duración** (no un token de 15 min que expira mientras el script corre o que requiere UI para renovar). La solución correcta es una **API Key** con permisos limitados (solo lectura, solo datos del usuario que la creó).

---

## Fase 0 — Seguridad primero (prerrequisito obligatorio)

> **Objetivo**: blindar la API existente antes de exponer más datos.

### 0-A: API Key para acceso máquina-a-máquina

Nuevo modelo y endpoints:

```sql
-- Tabla para claves de API (máquina-a-máquina, larga duración)
CREATE TABLE api_keys (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    name VARCHAR(100) NOT NULL,              -- Ej: "brain-sync", "backup-script"
    key_hash VARCHAR(64) NOT NULL,           -- SHA-256 del prefijo+secreto
    key_prefix VARCHAR(8) NOT NULL UNIQUE,   -- eco_abc12def (primeros 8 chars para identificar)
    scopes TEXT[] NOT NULL DEFAULT '{}',      -- ['analysis:read', 'positions:read']
    last_used_at TIMESTAMP,
    expires_at TIMESTAMP,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMP NOT NULL DEFAULT now()
);
CREATE INDEX idx_api_keys_key_hash ON api_keys(key_hash);
```

El cliente recibe la key completa una sola vez en la creación:
```
eco_abc12def_7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a
```

**Flujo de autenticación:**

```
Cliente                           API
  │                                │
  │ GET /api/analysis/summary      │
  │ Authorization: Bearer eco_...  │
  │───────────────────────────────>│
  │                                ├─ Extrae key_prefix → busca en BD
  │                                ├─ SHA-256(key_completa) == key_hash?
  │                                ├─ ¿expires_at? ¿is_active?
  │                                ├─ Actualiza last_used_at
  │                                │
  │<───────────────────────────────│ 200 OK (datos filtrados por user_id)
```

**Endpoint para gestionar API Keys** (solo desde la UI, protegido con login normal):

| Endpoint | Método | Descripción |
|----------|--------|-------------|
| `/api/me/api-keys` | GET | Lista tus API keys (solo prefijo, no el secreto) |
| `/api/me/api-keys` | POST | Crear nueva key (devuelve el secreto una vez) |
| `/api/me/api-keys/{id}` | DELETE | Revocar key |

**Tiempo estimado:** 1 sprint (incluye tests y migración).

### 0-B: Endpoint de login para integración headless

El brain necesita poder obtener un token JWT desde línea de comandos sin navegador. Añadir un flag al login actual:

```bash
# El brain hace esto al inicio
curl -s -X POST https://economy.local.app/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"miguel@...","password":"****","device":"brain-sync"}'
# → { "access_token": "...", "refresh_token": "..." }
```

El login ya existe, solo hay que asegurarse de que acepte JSON (no solo form) y documentar el endpoint. **No requiere desarrollo nuevo.**

### 0-C: Proteger todos los routers existentes

Añadir `Depends(get_current_user_id)` a todos los endpoints que hoy están abiertos:

```python
# Antes (inseguro):
@router.get("/investments")
def list_all(db: Session = Depends(get_db)):

# Después:
@router.get("/investments")
def list_all(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    user_role: str = Depends(get_current_user_role),
):
```

**Routers a proteger:**

| Router | Endpoints | Riesgo |
|--------|-----------|--------|
| `investment_router.py` | CRUD inversiones | Cartera completa |
| `instrument_router.py` | Catálogo de instrumentos | Bajo (datos públicos) pero coherente |
| `investment_composition_router.py` | Composición de fondos | Estrategia de inversión |
| `investment_log_router.py` | Historial de movimientos | Precios de compra/venta |
| `investment_instrument_router.py` | Instrumentos por inversión | Ídem |
| `income_router.py` | Ingresos personales | **Muy sensible** |
| `income_category_router.py` | Categorías de ingresos | Bajo |
| `expense_category_router.py` | Categorías de gastos | Bajo |
| `account_router.py` | Cuentas bancarias | **Saldos** |
| `bank_router.py` | Bancos | Bajo |
| `source_router.py` | Comercios | Bajo |
| `transfer_router.py` | Traspasos entre cuentas | Flujo de dinero |

**Tiempo estimado:** 1 sprint (~10-15 minutos por router, más tests).

---

## Fase 1 — Sincronización brain → API (con API Key)

> **Objetivo**: el brain consume datos de la app *hoy* con seguridad.

### 1.1 Crear API Key para el brain

Desde la UI: `Ajustes → API Keys → "brain-obsidian"` → obtener `eco_a1b2c3_...`.

### 1.2 Modificar scripts del brain

En `99-Sistema/scripts/`, crear o modificar:

**`sync_from_economy.py`** (nuevo):

```python
#!/usr/bin/env python3
"""
Sincroniza el brain con la API de Economy usando API Key.
Almacena los resultados en 99-Sistema/data/ para que los
scripts existentes (portfolio_engine.py, etc.) los consuman.
"""

import os, json, datetime, hashlib
from pathlib import Path
import requests

ROOT = Path(os.environ.get("BRAIN_ROOT", "/mnt/SRC/00-Inversiones"))
API_BASE = os.environ.get("ECONOMY_API", "https://economy.local.app/api")
API_KEY = os.environ.get("ECONOMY_API_KEY")  # eco_a1b2c3_...
# O desde un fichero fuera del repo:
# API_KEY = Path(ROOT / ".economy-key").read_text().strip()

HEADERS = {"Authorization": f"Bearer {API_KEY}"}
SYSDIR = ROOT / "99-Sistema" / "data"


def fetch(endpoint: str) -> dict | list:
    """Llamada autenticada a la API."""
    resp = requests.get(f"{API_BASE}/{endpoint}", headers=HEADERS, timeout=30)
    resp.raise_for_status()
    return resp.json()


def sync():
    snapshot = {
        "snapshot_date": datetime.datetime.utcnow().isoformat(),
        "api_version": "1.0",
        "positions": fetch("positions"),
        "accounts": fetch("accounts"),
        "cash_flow": fetch("analysis/cash-flow?from=2026-01-01&to=2026-12-27"),
        "portfolio_summary": fetch("analysis/portfolio-summary"),
    }
    SYSDIR.mkdir(parents=True, exist_ok=True)
    (SYSDIR / "economy_snapshot.json").write_text(
        json.dumps(snapshot, indent=2, ensure_ascii=False)
    )
    print(f"✓ Snapshot guardado: {snapshot['snapshot_date']}")


if __name__ == "__main__":
    sync()
```

**`refresh_brain.py`** (modificar):

La función `parse_xlsx()` se deja como fallback. Antes de parsear el Excel, se intenta cargar `economy_snapshot.json`. Si existe y tiene menos de 24h, se usa ese. Si no, se llama a `sync_from_economy.py` primero.

```python
def load_snapshot() -> dict | None:
    path = SYSDIR / "economy_snapshot.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    age = (datetime.datetime.utcnow() -
           datetime.datetime.fromisoformat(data["snapshot_date"])).total_seconds()
    if age > 86400:  # > 24h → obsoleto
        return None
    return data
```

**Tiempo estimado:** 2-4h. Sin cambios en Economy, solo scripting Python.

### 1.3 Añadir endpoint de análisis

Para que el brain no tenga que hacer 5 llamadas, un endpoint que devuelva todo:

```
GET /api/analysis/portfolio-summary
Authorization: Bearer eco_...
```

Devuelve en una llamada: cartera, flujo de caja, tasa de ahorro, asignación de activos, saldos. Es pura agregación SQL, no toca LLM.

**Tiempo estimado:** 1 sprint.

---

## Fase 2 — El brain como servicio dentro de la API

> **Objetivo**: el pipeline de análisis del brain se puede ejecutar desde la API.

### 2.1 Nuevo módulo: `api/services/brain/`

```
api/services/brain/
├── __init__.py
├── engine.py                  → Orquestador
├── evaluators/
│   ├── __init__.py
│   ├── asset_allocation.py    → ¿Estoy sobreexpuesto?
│   ├── cash_flow_health.py    → ¿Puedo invertir más?
│   ├── portfolio_rebalance.py → ¿Fuera de bandas?
│   ├── concentration_risk.py  → ¿Demasiado en un ISIN?
│   └── tax_impact.py          → Plusvalías latentes
├── reporters/
│   ├── __init__.py
│   ├── schema.py              → RecommendationSchema
│   └── markdown.py            → Render a Markdown
└── client/
    ├── __init__.py
    ├── llm_client.py          → Configurable (OpenAI, Claude…)
    └── prompts/
```

### 2.2 Pipeline de evaluación

```
1. Congelar datos
   ├── /api/analysis/portfolio-summary (Fase 1)
   └── snapshot en memoria

2. Evaluadores deterministas (sin LLM)
   ├── asset_allocation → distribución actual
   ├── cash_flow_health → tasa de ahorro, capacidad mensual
   ├── concentration_risk → top-5 posiciones, diversificación
   └── tax_impact → plusvalías/minusvalías latentes

3. Construir tesis (LLM)
   ├── Contexto: datos + evaluadores
   ├── Prompt estructurado (sin decisiones abiertas)
   └── Output: diagnóstico + recomendación inicial

4. Contra-tesis (LLM, mismo modelo, prompt diferente)
   ├── "Dame 3 razones para NO hacer lo que recomiendas"
   └── Se incluye en la recomendación final

5. Ensamblar RecommendationSchema
   ├── Diagnóstico | Postura | Evidencias | Tesis favorable
   ├── Tesis contraria | Alternativas (incluye no actuar)
   ├── Recomendación o NO EVALUABLE | Riesgos
   └── Invalidación | Seguimiento | Confianza

6. Persistir
   └── brain_decisions (tabla nueva)
```

### 2.3 Nuevos endpoints (todos protegidos con API Key + JWT)

| Endpoint | Método | Descripción |
|----------|--------|-------------|
| `/api/brain/evaluate` | POST | Ejecuta el pipeline completo |
| `/api/brain/check-alerts` | GET | Banderas de alerta (bandas, concentración) |
| `/api/brain/history` | GET | Últimas N evaluaciones |
| `/api/brain/decisions/{id}` | GET | Una recomendación concreta |

### 2.4 Nueva tabla

```sql
CREATE TABLE brain_decisions (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    snapshot JSONB NOT NULL,                    -- Datos congelados
    decision_type VARCHAR(50) NOT NULL,         -- 'evaluation' | 'alert' | 'rebalance'
    schema_version INTEGER NOT NULL DEFAULT 1,
    payload JSONB NOT NULL,                     -- RecommendationSchema completo
    executed BOOLEAN NOT NULL DEFAULT false,
    executed_at TIMESTAMP,
    invalidated BOOLEAN NOT NULL DEFAULT false,
    invalidated_at TIMESTAMP,
    invalidated_reason TEXT,
    model_used VARCHAR(100),                    -- Ej: "claude-sonnet-4"
    confidence DECIMAL(3,2),                    -- 0.00 - 1.00
    created_at TIMESTAMP NOT NULL DEFAULT now()
);
```

**Tiempo estimado:** 2 sprints.

---

## Fase 3 — Frontend

> **Objetivo**: ver las recomendaciones del brain desde la app.

Nueva ruta Angular `/investments/brain`:
- **Dashboard**: última evaluación, alertas activas (si las hay).
- **Ver recomendación**: el RecommendationSchema renderizado con Angular Material.
- **Historial**: evaluaciones pasadas, con filtro por fecha/tipo.
- **Acción**: marcar como "ejecutada" o "invalidada" (la UI, no el brain, ejecuta).

El Markdown del brain se renderiza con marked + Angular sanitizer.

**Tiempo estimado:** 1-2 sprints.

---

## Fase 4 — Alertas automáticas y Watchlist

> **Objetivo**: el brain monitoriza cambios sin intervención del usuario.

- Worker asíncrono (APScheduler o tarea recurrente) ejecuta `check-alerts` diariamente.
- Cuando se detecta una alerta (banda de asignación rota, concentración > umbral, movimiento de precio > X%), se crea un registro en `brain_decisions` con `decision_type = 'alert'`.
- El frontend muestra alertas no leídas.
- Watchlist: el usuario puede marcar ISINs para seguimiento. Cuando el precio se mueve fuera de un rango, alerta.

**Tiempo estimado:** 1 sprint (sin contar el worker infra).

---

## Resumen de esfuerzo y seguridad

| Fase | Descripción | Esfuerzo | ¿Requiere cambios en Economy? | Seguridad |
|------|-------------|----------|------------------------------|-----------|
| **0** | API Keys + proteger routers | ~2 sprints | Sí | ✅ **Obligatorio antes de cualquier integración** |
| **1** | Sincronización brain → API | ~2-4h script | Solo endpoint `portfolio-summary` | Usa API Key de Fase 0 |
| **2** | Motor brain como servicio | ~2 sprints | Sí | Usa API Key + JWT |
| **3** | Frontend panel brain | ~1-2 sprints | Sí (ruta nueva) | Login normal |
| **4** | Alertas automáticas | ~1 sprint | Sí (worker) | Usa API Key |

### Lo que NO se hace

- No se expone la BD directamente al brain.
- No se guardan contraseñas del brain en ningún lado (la API Key se pasa por variable de entorno o fichero fuera del repo).
- No se ejecutan órdenes desde el brain (solo recomendaciones).
- No se mezclan datos de distintos usuarios (todo filtrado por `user_id` del token/API Key).

### Recomendación de orden

1. **Fase 0 (seguridad)** — antes de nada. Sin esto, el brain no debería consumir la API porque los datos están abiertos.
2. **Fase 1** — se puede empezar en paralelo con la Fase 0 (el script se escribe contra la API, cuando esté protegida solo hay que añadir el header `Authorization`).
3. **Fase 2** — solo cuando 0 y 1 estén estables.
4. **Fase 3 y 4** — cuando el motor del brain funcione y el usuario haya validado que las recomendaciones son útiles.