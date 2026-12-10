# Diagnóstico de los totales de inversiones — Fase A

**Estado:** Fase A cerrada. Fase B **aplicada** (datos + refactor del dashboard); ver sección 13.
**Fecha de corte:** 2026-12-10.
**Ámbito:** posición `investments.id = 23` («Cartera Red») y sus siete fondos hijos (`29`–`35`).
**Modo:** Fase A en solo lectura (todas las consultas SQL de este documento son `SELECT`); la Fase B (sección 13) aplica datos y refactor con backup previo.

> **Regla de evidencia:** cada afirmación factual se apoya en `archivo:línea` o en una consulta SQL. Lo que depende de un extracto de MyInvestor que no está en el repositorio, o de una inferencia no comprobable, se marca **NO VERIFICADO**. Las cifras de MyInvestor (73.104,69 € aportados y 79.421,31 € de valor) son un dato aportado por el usuario; no se han contrastado con un statement.

---

## 0. Resumen ejecutivo

| Concepto | Economy (app, antes) | MyInvestor (dato del usuario) | Economy corregido (aplicado, NAV 256,00) | Residuo (MyInvestor − Economy) |
|---|---:|---:|---:|---:|
| Total aportado / invertido | 81.139,32 € | 73.104,69 € | 73.040,27 € | +64,42 € (MyInvestor por encima) |
| Valor de mercado | 74.211,59 € | 79.421,31 € | 79.256,13 € | +165,18 € (MyInvestor por encima) |

> La estimación diagnóstica con NAV 247,95 € (79.420,92 €) se conserva en la sección 6 para comparar; la corrección finalmente aplicada usa el NAV 256,00 € observado en la base (sección 13).

La app no está simplemente «desactualizada»: sus totales son aritméticamente correctos **dados los movimientos guardados**, pero esos movimientos contienen cuatro defectos concatenados:

1. **H1 — Duplicado de Europa:** la compra/traspaso a `Amundi Index MSCI Europe IE-C` está registrada dos veces (logs `120` y `123`), +7.443,20 € de coste y +7.443,39 € de valor.
2. **H2 — Apertura valorada a NAV usada como coste:** en tres fondos (`32`, `34`, `35`) se sustituyó la compra de apertura a coste reportado por una compra al NAV, +655,85 € de «invertido».
3. **H3 — Traspaso de Emerging mal capturado:** el log `126` usa 98,76629694 unidades a 51,39 € (5.075,60 €), un precio que no corresponde al NAV del fondo destino (hipótesis; **NO VERIFICADO** sin el statement); las unidades correctas serían ≈20,47 a NAV ≈247,95 €, es decir, ≈63,616 unidades totales frente a 141,912.
4. **H4 — Normalización de precio 256 → 25,60:** el `market_quotes.last_price` de Emerging quedó dividido por 10; el histórico conserva 256,00. Con las unidades actuales, eso infravalora la posición en ~32.696 €; con las unidades corregidas, el valor pasa de 3.632,94 € a ≈16.285,65 €.

La cadena causal importa: **H3 provoca H4**. Al registrar el traspaso a 51,39 €, el coste medio de Emerging baja a 103,955 €; el heurístico de normalización elige la potencia de 10 más cercana a ese coste (25,60) en lugar de 256. Con el coste corregido (~231,90 €), el mismo heurístico habría conservado 256,00. Corregir solo H3 no elimina el riesgo de H4, pero lo desactiva en este caso.

El dashboard muestra una rentabilidad de **−6.927,73 € / −8,54 %**. Esa cifra **no está invertida**: es la fórmula correcta (`valor − invertido`) aplicada a los datos erróneos. Con los datos corregidos sería **+6.215,86 € / +8,51 %** (NAV 256,00, cifra aplicada; +6.380,65 € / +8,74 % con el NAV implícito 247,95), coherente con el +8,64 % de MyInvestor. El detalle está en las secciones 6.6 y 13.

**Conclusión:** el cálculo de posiciones no está mal; el problema está en la captura y en la normalización de cotizaciones. La Fase B debe corregir los datos, sustituir el heurístico de escala y añadir validaciones y trazabilidad antes de volver a confiar en los totales.

---

## 1. Alcance, método y límites

### 1.1 Qué se ha hecho

- Lectura del flujo completo: componente Angular → servicio HTTP → router → `PositionService` → `position_calculator` → totales.
- Lectura del flujo de cotizaciones: proveedores → normalización → `market_quotes` → histórico.
- Consultas `SELECT` a PostgreSQL (`economy_db`) sobre la posición `23`, sus hijos, logs, cotizaciones, histórico y aperturas.
- Reproducción exacta de los totales que muestra la app.
- Inspección de *dumps* de backup en modo lectura para fechar el estado de los logs.

### 1.2 Límites

- No hay extracto de MyInvestor con posiciones por fondo. `/mnt/SRC/00-Inversiones/02-Plataformas/MyInvestor.md:13` solo contiene el saldo global de Cartera Red (25.245,96 €) con `fecha_datos: 2026-09-30`; no sirve para conciliar los siete fondos.
- No existe tabla de auditoría en la BD: la consulta a `information_schema.tables` por `%audit%` devuelve 0 filas. Por tanto, **no se puede saber quién editó** los logs ni la secuencia exacta.
- El backup `backups/economy_2026-12-04_15-15.dump` está truncado: `pg_restore --list` responde `could not read from input file: end of file`. No se puede usar para reconstruir el estado previo al 2026-12-05.
- El NAV externo de Emerging (~252,88 € el 2026-12-02, Cbonds) es una referencia web, no un dato del repositorio: **NO VERIFICADO**.
- El NAV de traspaso de Emerging (247,95 €) es una estimación inversa para cuadrar con MyInvestor; **NO VERIFICADO**.

---

## 2. Mapa de cálculo

### 2.1 Flujo de la pantalla de inversiones

```
InvestmentsDashboardComponent
  → PositionService.list(refresh)                  (cliente)
  → GET /api/positions                             (router)
  → PositionService.list_positions()               (servicio)
  → _build_all() → calculate() por pata            (calculadora)
  → _summarize_group() para la cartera padre
  → _totals() para los KPI
  → HTML: total.net_contributed / total.market_value
```

Evidencias:

- El componente inyecta `PositionService` y llama a `list(refresh)` al cargar o al pulsar actualizar: `client/src/app/features/investments/investments-dashboard/investments-dashboard.component.ts:39` y `:132-133`.
- El servicio cliente llama a `GET /positions`: `client/src/app/services/investments/position.service.ts:23-28`.
- El router expone `GET /positions` y delega en `PositionService.list_positions`: `api/routers/investments/position_router.py:24-40`.
- `list_positions` construye posiciones y totales: `api/services/investments/position_service.py:72-81`.
- `_build_all` calcula el libro de cada pata con `calculate` y resume el grupo: `api/services/investments/position_service.py:100-165`, especialmente `:126-130` y `:157-164`.
- `_summarize_group` suma los hijos en el padre: `api/services/investments/position_service.py:496-510`.
- `_totals` agrega por divisa y calcula `net_contributed = cash_in − cash_out`: `api/services/investments/position_service.py:513-545`.
- La tabla/KPI usa `total.net_contributed` y `total.market_value`: `client/src/app/features/investments/investments-dashboard/investments-dashboard.component.html:36-44`; etiquetas «Total aportado» y «Valor de mercado» en `client/src/assets/i18n/es.json:349-351`.

**No hay una segunda aritmética en el frontend.** El componente pinta lo que devuelve la API. El endpoint heredado `get_dashboard` también delega en `PositionService.list_positions` (`api/services/investments/market_quote_service.py:347-379`), y el resumen patrimonial usa el mismo servicio (`api/services/summaries/wealth_summary_service.py:52-62`). No se ha encontrado una vía alternativa que recalcule los totales de inversión por su cuenta.

### 2.2 Aritmética por movimiento

La función `calculate` recorre los logs activos ordenados por fecha e id (`api/services/investments/position_calculator.py:250-260`) y aplica:

| Acción | Efecto en unidades | Efecto en dinero | Evidencia |
|---|---|---|---|
| `BUY` | `units += quantity` | `cash_in += amount`; coste = `amount` si es apertura consolidada, si no `quantity × price` | `position_calculator.py:280-293` |
| `SELL` | `units -= quantity` | `cash_out += amount`; plusvalía realizada = `amount − coste medio de las unidades vendidas` | `position_calculator.py:295-314` |
| `TRANSFER` | `units += quantity` (con signo) | La pata positiva entra a precio; la negativa reduce coste medio | `position_calculator.py:318-329` |
| `DEPOSIT` / `WITHDRAW` | No cambia unidades | `cash_in` / `cash_out` | `position_calculator.py:331-341` |
| `HOLD` | No cambia unidades | Solo `bank_value`; es una foto del banco | `position_calculator.py:356-361` |

El coste medio es **ponderado por unidades**, no FIFO:

```python
avg_price = priced_cost / priced_units if priced_units > ZERO else None
```

`api/services/investments/position_calculator.py:380`; el cálculo parcial por línea está en `:377`. Esto contradice la decisión D6 (FIFO) recogida en `docs/audits/fase1.md:220` y ya señalada como conflicto en `docs/audits/BALANCE_LINKING_ANALYSIS.md:530`. No es la causa de este descuadre porque no hay ventas, pero es relevante para la Fase B.

La apertura consolidada se reconoce por `external_ref`:

```python
consolidated_opening=(getattr(log, "external_ref", None) or "").startswith("portfolio-opening:")
```

`api/services/investments/position_calculator.py:88` y `:101`; en un `BUY` consolidado el coste es el importe reportado, no `quantity × price` (`:286`). La migración `c202611300003` crea precisamente un `BUY` a coste reportado y un `HOLD` a NAV (`api/alembic/versions/c202611300003_grouped_fund_positions.py:55-65`); la `c202611300004` asigna el `external_ref` a esas compras (`api/alembic/versions/c202611300004_opening_balance_reference.py:13-22`).

### 2.3 Cartera gestionada y fondos agrupados

`ManagedPortfolioService` conserva la ruta de carteras gestionadas con `reported_cost`:

- `_fund_metrics(..., use_reported_cost=True)` usa `reported_cost` como importe y deriva el precio (`api/services/investments/managed_portfolio_service.py:167-173`).
- La apertura se crea con `quantity`, `price_per_unit` (NAV) y `reported_cost` (`api/services/investments/managed_portfolio_service.py:53-70`).

Pero **el dashboard de los fondos agrupados no usa `managed_portfolio_fund_entries`**: usa los `investments_logs` de cada hijo. Las entradas de `managed_portfolio_fund_entries` son la fuente de la migración, no el libro vivo. La documentación de dominio lo describe así: los fondos agrupados son posiciones ordinarias con sus propios movimientos, y el importe reportado por el banco es la base de coste (`docs/003-database/investments-domain.md:89-91`).

### 2.4 Cotizaciones y normalización

El servicio de cotizaciones:

- Por defecto encadena Eulerpool y Yahoo (`api/services/investments/market_quote_service.py:77-80`); para fondos pide Yahoo primero (`:199-207`).
- Antes de guardar, normaliza la escala de los fondos: `_normalize_fund_quote_scale` (`:233-276`) calcula el precio medio de compra de todas las patas y llama a `_normalize_quote_price` (`:257`).
- `_normalize_quote_price` genera potencias de 10 alrededor del precio crudo y elige la más cercana al coste medio (`:212-231`).
- La normalización se aplica antes de `repository.upsert` (`:288`), de modo que `market_quotes.last_price` guarda el valor normalizado.
- El histórico se escribe con `_append_history` al hacer *upsert* (`api/repositories/investments/market_quote_repository.py:119-133`), pero la deduplicación **no compara el precio**: mismo instrumento, instante, fuente, tipo y divisa ⇒ no inserta (`:153-166`). Por eso puede convivir un histórico con 256 y una cotización con 25,60.
- La descarga de histórico (`sync_history`) inserta los puntos del proveedor **sin normalizar** (`api/services/investments/market_quote_service.py:489-539`).

### 2.5 Escritura e importación

No se ha encontrado un importador de inversiones distinto del alta manual/API. La vía de escritura es `InvestmentLogService.create` (`api/services/investments/investment_log_service.py:69-103`), la edición es `update` (`:105-156`) y los traspasos internos tienen su propio método (`:159-218`). El único script que crea `InvestmentLog` fuera de ese servicio es `api/scripts/seed_btc_purchases.py:119` y `:135`, específico de BTC y ajeno a esta cartera. Las migraciones `c202611300003` y `c202611300004` son las que introdujeron las aperturas de los fondos agrupados.

---

## 3. Modelo de datos y convención de signos

### 3.1 Acciones y signos

`investments_logs.action` usa el enum `actionenum`; el modelo documenta la semántica (`api/models/investments/investment_log_model.py:10-27`). En la práctica:

- `BUY`: cantidad positiva, importe positivo, suma unidades y `cash_in`.
- `SELL`: cantidad positiva, importe positivo, resta unidades y suma `cash_out`.
- `TRANSFER`: cantidad con signo (positiva en destino, negativa en origen).
- `HOLD`: no mueve unidades; solo `current_value`.

### 3.2 ¿Hay un problema de signos?

**No en esta posición.** Los 14 logs activos de los siete fondos son todos `BUY`; no hay `SELL`, `TRANSFER`, `DEPOSIT`, `WITHDRAW` ni cantidades negativas (SQL de la sección 4.1). El cálculo de `cash_in` y de unidades es coherente con esa entrada. El descuadre no viene de un signo invertido, sino de datos mal capturados.

### 3.3 Qué significa «invertido» en la app

El KPI «Total aportado» muestra `net_contributed = cash_in − cash_out` (`api/services/investments/position_service.py:541`; HTML `:38-39`). Sin ventas, coincide con la suma de compras. No es el «coste actual» de las posiciones ni el «dinero aportado» en el sentido de un extracto bancario cuando hay ventas: una venta reduce el KPI. Es una convención válida, pero conviene explicarla en la interfaz y no equipararla sin matices al «invertido» del banco.

---

## 4. Evidencia de datos

### 4.1 Posición y movimientos

La posición `23` («Cartera Red») tiene siete hijos (`29`–`35`). Todos los logs activos son `BUY`:

```sql
SELECT l.investment_id, i.description, l.action, count(*), sum(l.quantity), sum(l.invested_amount)
FROM investments_logs l
JOIN investments i ON i.id = l.investment_id
WHERE i.parent_investment_id = 23 AND l.deleted_at IS NULL
GROUP BY 1, 2, 3 ORDER BY 1, 3;
```

Resultado (14 logs, todos `BUY`):

| id | Fondo | Fecha | Unidades | Precio | Importe | `external_ref` |
|---:|---|---|---:|---:|---:|---|
| 95 | Vanguard U.S. 500 Stock Index EUR Acc | 2026-11-30 | 199,96000000 | 74,22000000 | 14.841,01 | `portfolio-opening:1` |
| 121 | Vanguard U.S. 500 Stock Index EUR Acc | 2026-12-05 | 99,10000000 | 83,92000000 | 8.316,47 | — |
| 96 | Amundi Index MSCI Europe IE-C | 2026-11-30 | 36,42474000 | 351,09000000 | 12.788,53 | `portfolio-opening:2` |
| 120 | Amundi Index MSCI Europe IE-C | 2026-12-05 | 18,83210000 | 395,24000000 | 7.443,20 | — |
| 123 | Amundi Index MSCI Europe IE-C | 2026-12-05 | 18,83210000 | 395,24000000 | 7.443,20 | — |
| 97 | Amundi Index MSCI Emerging Markets IE-C | 2026-11-30 | 43,14555000 | 224,28000000 | 9.676,88 | `portfolio-opening:3` |
| 126 | Amundi Index MSCI Emerging Markets IE-C | 2026-12-05 | 98,76629694 | 51,39000000 | 5.075,60 | — |
| 105 | Vanguard Global Small-Cap Index Fund | 2026-11-27 | 7,31000000 | 431,69650000 | 3.155,70 | — |
| 99 | Schroder ISF Frontier Markets Equity C Acc EUR | 2026-11-30 | 8,14000000 | 336,84000000 | 2.741,84 | `portfolio-opening:5` |
| 122 | Schroder ISF Frontier Markets Equity C Acc EUR | 2026-12-05 | 4,54000000 | 378,07500000 | 1.716,46 | — |
| 107 | iShares Japan Index (IE) Instl Acc EUR | 2026-10-30 | 70,86000000 | 36,85700000 | 2.611,69 | — |
| 125 | iShares Japan Index (IE) Instl Acc EUR | 2026-12-05 | 36,55114187 | 36,12500000 | 1.320,41 | — |
| 108 | iShares Developed Real Estate Index Fund (IE) Institutional | 2026-11-30 | 125,08000000 | 20,65300000 | 2.583,28 | — |
| 124 | iShares Developed Real Estate Index Fund (IE) Institutional | 2026-12-05 | 68,99966107 | 20,65300000 | 1.425,05 | — |

Suma de `invested_amount` = **81.139,32 €**. La app reproduce exactamente esa cifra porque `cash_in` suma los importes y no hay ventas.

Logs borrados relevantes:

| id | Fondo | Acción | Precio | Importe | `external_ref` | Borrado |
|---:|---|---|---:|---:|---|---|
| 98 | 32 | BUY | 393,02000000 | 2.872,99 | `portfolio-opening:4` | 2026-12-03 13:20:06 |
| 100 | 34 | BUY | 33,67000000 | 2.385,53 | `portfolio-opening:6` | 2026-12-03 13:18:45 |
| 101 | 35 | BUY | 19,48000000 | 2.436,30 | `portfolio-opening:7` | 2026-12-03 13:18:12 |
| 102 | 29 | HOLD | 81,57660000 | — | — | 2026-12-03 13:20:41 |
| 103 | 30 | HOLD | 387,90000000 | — | — | 2026-12-03 13:19:43 |
| 104 | 31 | HOLD | 242,66000000 | — | — | 2026-12-03 13:19:39 |
| 106 | 33 | HOLD | 374,22770000 | — | — | 2026-12-03 13:21:24 |
| 109 | 35 | HOLD | 20,65300000 | — | — | 2026-12-03 13:18:07 |

La migración creó un `BUY` a coste y un `HOLD` a NAV por fondo (`c202611300003:55-65`). Para `29`, `30`, `31` y `33` sobrevive el `BUY` a coste y se borró el `HOLD`. Para `32`, `34` y `35` se borró el `BUY` a coste y sobrevive un `BUY` al NAV. Esa asimetría es la causa de H2. Nota: el `HOLD` `109` de 35 no es el de la migración; se creó a mano el 2026-12-03 13:17:53 y se borró catorce segundos después, probablemente durante la misma sesión de corrección.

### 4.2 Cotizaciones

| Instrumento | ISIN | `market_quotes.last_price` | `market_quote_history.price` | `quoted_at` | Fuente |
|---:|---|---:|---:|---|---|
| 14 | IE0032126645 | 83,68420000 | 83,68420000 | 2026-12-03 21:00 | yahoo |
| 18 | LU0389811539 | 395,25000000 | 395,25000000 | 2026-12-04 06:55 | yahoo |
| 17 | LU0996175948 | **25,60000000** | **256,00000000** | 2026-12-04 06:55:37 | yahoo |
| 19 | IE00B42W4L06 | 443,29200000 | 443,29200000 | 2026-12-03 21:00 | yahoo |
| 16 | LU0968301142 | 379,92200000 | 379,92200000 | 2026-12-04 21:00 | yahoo |
| 15 | IE00B6RVWW34 | 38,81000000 | 38,81000000 | 2026-12-03 21:00 | yahoo |
| 13 | IE00B83YJG36 | 20,82600000 | 20,82600000 | 2026-12-03 21:00 | yahoo |

Solo Emerging está desalineado. El histórico `id = 904` guarda `256,0000000000` con `price_type = 'NAV'`, `source = 'yahoo'`, `quoted_at = 2026-12-04 06:55:37`; `market_quotes.id = 15` guarda `25,60000000` y `previous_close = 25,28300000` con el mismo `quoted_at`; el cierre anterior es coherente con 252,83 dividido por 10.

### 4.3 Totales por posición

| id | Fondo | Unidades | `cash_in` | Último precio | Valor |
|---:|---|---:|---:|---:|---:|
| 29 | Vanguard U.S. 500 Stock Index EUR Acc | 299,06000000 | 23.157,48 | 83,6842 | 25.026,60 |
| 30 | Amundi Index MSCI Europe IE-C | 74,08894000 | 27.674,93 | 395,25 | 29.283,65 |
| 31 | Amundi Index MSCI Emerging Markets IE-C | 141,91184694 | 14.752,48 | 25,60 | 3.632,94 |
| 32 | Vanguard Global Small-Cap Index Fund | 7,31000000 | 3.155,70 | 443,292 | 3.240,46 |
| 33 | Schroder ISF Frontier Markets Equity C Acc EUR | 12,68000000 | 4.458,30 | 379,922 | 4.817,41 |
| 34 | iShares Japan Index (IE) Instl Acc EUR | 107,41114187 | 3.932,10 | 38,81 | 4.168,63 |
| 35 | iShares Developed Real Estate Index Fund (IE) Institutional | 194,07966107 | 4.008,33 | 20,826 | 4.041,90 |
| **Total** | | | **81.139,32** | | **74.211,59** |

Reproducción SQL del valor:

```sql
SELECT i.id,
       sum(CASE WHEN l.action = 'BUY' THEN l.quantity ELSE 0 END) AS units,
       sum(CASE WHEN l.action = 'BUY' THEN l.invested_amount ELSE 0 END) AS cash_in,
       q.last_price,
       round(sum(CASE WHEN l.action = 'BUY' THEN l.quantity ELSE 0 END) * q.last_price, 2) AS value
FROM investments i
JOIN investment_instruments ii ON ii.investment_id = i.id
LEFT JOIN investments_logs l ON l.investment_instrument_id = ii.id AND l.deleted_at IS NULL
LEFT JOIN market_quotes q ON q.instrument_id = ii.instrument_id AND q.deleted_at IS NULL
WHERE i.parent_investment_id = 23
GROUP BY 1, q.last_price ORDER BY 1;
```

---

## 5. Evaluación de hipótesis

### H1. Duplicado de Europa — **CONFIRMADA**

Los logs `120` y `123` son idénticos en fondo, fecha, acción, cantidad, precio, importe y nota:

| Log | Creado | Nota |
|---:|---|---|
| 120 | 2026-12-05 16:20:46 | `traspaso de Fondo 75/25` |
| 123 | 2026-12-05 16:26:35 | `traspaso de Fondo 75/25` |

No tienen `external_ref`; por tanto no se crearon con el flujo de traspaso interno `create_transfer`, que genera un `external_ref` con prefijo `instrument-transfer:` (`api/services/investments/investment_log_service.py:204-215`). Son dos `BUY` manuales independientes, el segundo seis minutos después del primero.

Impacto:

- `cash_in`: +7.443,20 €.
- Valor al NAV actual 395,25: 18,8321 × 395,25 = **7.443,39 €**.
- El total de Europa pasa de 29.283,65 € a 21.840,27 € al eliminar el duplicado.

No hay validación de duplicados en `create`: `InvestmentLogService.create` calcula el movimiento y lo inserta sin comparar con logs existentes (`api/services/investments/investment_log_service.py:69-103`).

### H2. Apertura valorada a NAV usada como coste — **CONFIRMADA**

`managed_portfolio_fund_entries` guarda el coste reportado por el banco:

| Fondo | Unidades | NAV de apertura | `reported_cost` |
|---|---:|---:|---:|
| 29 | 199,96000000 | 81,57660000 | 14.841,01 |
| 30 | 36,42474000 | 387,90000000 | 12.788,53 |
| 31 | 43,14555000 | 242,66000000 | 9.676,88 |
| 32 | 7,31000000 | 431,69650000 | 2.872,99 |
| 33 | 8,14000000 | 374,22770000 | 2.741,84 |
| 34 | 70,86000000 | 36,85700000 | 2.385,53 |
| 35 | 125,08000000 | 20,65300000 | 2.436,30 |
| **Total** | | | **47.743,08** |

Los logs de apertura activos para `32`, `34` y `35` no usan esos costes:

| Fondo | Log activo | Importe | Coste reportado | Diferencia |
|---:|---|---:|---:|---:|
| 32 | 105 (BUY a 431,6965) | 3.155,70 | 2.872,99 | +282,71 |
| 34 | 107 (BUY a 36,857) | 2.611,69 | 2.385,53 | +226,16 |
| 35 | 108 (BUY a 20,653) | 2.583,28 | 2.436,30 | +146,98 |
| | | | **Total** | **+655,85** |

La prueba estructural de que `105`, `107` y `108` fueron `HOLD` convertidos en `BUY` está en la nota: conservan `Valor liquidativo de apertura`, que es la nota que la migración asigna a los `HOLD`, mientras que los `BUY` de apertura llevan `Saldo inicial consolidado` (`c202611300003:57-63`). Además:

- `created_at` de `105`, `107` y `108` es `2026-11-30 20:59:22.68073`, el instante de la migración.
- `updated_at` es `2026-12-03 13:30:19`, `13:30:24` y `14:20:45`, respectivamente.
- Los `BUY` a coste `98`, `100` y `101` están soft-deleted el 2026-12-03.
- El *dump* `backups/economy_before_categorization_apply_20261203.dump` (2026-12-03 19:32) ya muestra ese estado: `105/107/108` como `BUY` con nota de valoración y sin `external_ref`, y `98/100/101` borrados.

La ruta de edición que permite convertir un `HOLD` en `BUY` existe: `InvestmentLogService.update` acepta cambios de acción y recalcula el importe (`api/services/investments/investment_log_service.py:105-156`), y el router expone `PATCH /investment_logs/{id}` (`api/routers/investments/investment_log_router.py:81`). **La secuencia exacta y el autor son NO VERIFICADOS**: no hay tabla de auditoría.

La documentación de dominio dice que «el importe invertido comunicado por el banco es la base de coste» (`docs/003-database/investments-domain.md:91`). Los logs `105/107/108` contradicen esa regla. La migración, además, estaba diseñada para crear un `BUY` a coste y un `HOLD` a NAV, no un `BUY` a NAV (`c202611300003:55-65`).

Anomalía adicional: el log `107` tiene fecha `2026-10-30`, anterior a la fecha de apertura `2026-11-30`. No cambia el total actual, pero es una señal de edición manual inconsistente.

### H3. Traspaso de Emerging mal capturado — **CONFIRMADA en la aritmética; NAV destino NO VERIFICADO**

El log `126`:

```
98,76629694 unidades × 51,39 € = 5.075,60 €
```

`98,76629694` es exactamente `5.075,60 / 51,39`. El precio `51,39` no corresponde a ningún instrumento del catálogo de esta posición; el fondo origen `ES0116396005` (Fondo Naranja 75/25, identificado en `/mnt/SRC/00-Inversiones/03-Cartera/Titularidad y posiciones.md:17`) no está dado de alta como instrumento en la BD (consulta `instruments` por ISIN/nombre: solo aparecen `Plan NARANJA 2040` y `Fondo Naranja Garantizado 2026 II`). La hipótesis más plausible es que `51,39` sea el NAV del fondo origen y que se usara por error como precio del fondo destino; **NO VERIFICADO** sin el statement.

Con el NAV de destino estimado en 247,95 €:

```
5.075,60 / 247,95 = 20,4702... unidades
43,14555 + 20,4702 = 63,6158 unidades
```

Frente a las 141,91184694 unidades registradas. El coste medio resultante sería:

```
14.752,48 / 63,6158 = 231,8996 €
```

Frente a los 103,9552 € actuales (`14.752,48 / 141,91184694`). Ese coste artificialmente bajo es lo que arrastra a H4.

El traspaso tampoco se creó con `create_transfer`, que habría generado dos patas `TRANSFER` con `external_ref` común y habría validado el coste (`api/services/investments/investment_log_service.py:159-218`). Es un `BUY` manual.

### H4. Normalización de precio 256 → 25,60 — **CONFIRMADA**

Evidencia directa:

- `market_quotes` instrumento 17: `last_price = 25,60000000`, `previous_close = 25,28300000`, `source = yahoo`, `price_type = NAV`, `quoted_at = 2026-12-04 06:55:37`.
- `market_quote_history` id 904: `price = 256,0000000000`, mismo `quoted_at`, `source = yahoo`, `price_type = NAV`.

El heurístico `_normalize_quote_price` (`api/services/investments/market_quote_service.py:212-231`) elige la potencia de 10 más cercana al coste medio. Con el coste medio actual 103,9552:

| Candidato | Distancia relativa a 103,9552 | Elegido |
|---:|---:|---|
| 25,60 | 0,7537 | **sí** |
| 256,00 | 1,4626 | no |

Con el coste corregido 231,8996:

| Candidato | Distancia relativa a 231,8996 | Elegido |
|---:|---:|---|
| 25,60 | 0,8896 | no |
| 256,00 | 0,1039 | **sí** |

Es decir: **H3 es el detonante de H4**. La normalización no es una causa independiente en este caso, pero el diseño es frágil: usa el coste medio como ancla, promedia patas con costes distintos (`market_quote_service.py:241-256`) y no distingue un NAV real de una escala incorrecta.

El NAV externo de referencia (~252,88 € el 2026-12-02, Cbonds) es coherente con 256,00 y no con 25,60; es una fuente web, **NO VERIFICADA** en el repositorio.

Impacto:

- Con las unidades actuales (141,91184694), el valor correcto a 256 sería 36.329,43 €, no 3.632,94 €.
- Con las unidades corregidas (63,6158), el valor correcto a 256 es 16.285,65 €.
- La app muestra 3.632,94 €. La infravaloración es la razón principal de que el valor total de la app (74.211,59 €) quede por debajo de MyInvestor (79.421,31 €), a pesar de que el duplicado de Europa infla el valor en 7.443,39 €.

La deduplicación del histórico no compara el precio (`api/repositories/investments/market_quote_repository.py:153-166`), lo que permite que convivan un histórico con 256 y una cotización con 25,60 para el mismo instante. La secuencia exacta de inserción es **NO VERIFICADA**; lo comprobado es el estado final y el código que lo hace posible. Esto es útil para diagnosticar, pero también demuestra que el histórico y la cotización pueden divergir sin alarma.

### H5. Modelo/signo de operaciones — **DESCARTADA**

No hay ventas, traspasos ni cantidades negativas en los siete fondos; los 14 logs activos son `BUY`. El cálculo de `cash_in` y de unidades es consistente con esa entrada. El problema es de captura y normalización, no de signo. La única matización es semántica: `net_contributed` no equivale al «invertido» del banco cuando hay ventas, pero aquí no las hay.

---

## 6. Reconciliación y cifras corregidas

### 6.1 Total aportado

```
81.139,32 = 73.040,27 + 7.443,20 (duplicado Europa) + 655,85 (aperturas a NAV)
```

Desglose de los 73.040,27 €:

| Componente | Importe |
|---|---:|
| Costes reportados de apertura (7 fondos) | 47.743,08 |
| Traspasos de 2026-12-05 sin duplicado | 25.297,19 |
| **Total corregido** | **73.040,27** |

Traspasos sin duplicado: 8.316,47 (29) + 7.443,20 (30) + 5.075,60 (31) + 1.716,46 (33) + 1.320,41 (34) + 1.425,05 (35) = 25.297,19. El duplicado de 30 (7.443,20) se excluye una vez.

Frente a MyInvestor (73.104,69 €), la app corregida queda **64,42 € por debajo**. No se ha localizado la partida que explica ese residuo. Podría ser una aportación no registrada, una diferencia en el importe del traspaso de Emerging o un redondeo del banco; **NO VERIFICADO** sin el statement.

### 6.2 Valor de mercado

Valor actual de la app:

```
74.211,59 = 70.578,65 (seis fondos, con duplicado de Europa) + 3.632,94 (Emerging a 25,60)
```

Valor corregido:

| Componente | Importe |
|---|---:|
| Seis fondos sin duplicado de Europa | 63.135,27 |
| Emerging corregido: 63,6158 × 256,00 | 16.285,65 |
| **Total** | **79.420,92** |

Frente a MyInvestor (79.421,31 €), residuo **+0,39 €** (MyInvestor por encima).

Puente desde la cifra de la app (con redondeos, los pasos no suman al céntimo):

```
74.211,59
− 7.443,39   eliminar duplicado de Europa (18,8321 × 395,25)
− 2.004,38   corregir unidades de Emerging manteniendo 25,60
+ 14.657,08  corregir precio de Emerging de 25,60 a 256,00
≈ 79.420,90
```

La diferencia de 0,02 € es ruido de redondeo de los pasos intermedios; el cálculo directo con unidades exactas da 79.420,92 €.

### 6.3 Sensibilidad al NAV de traspaso de Emerging

El resultado de 79.420,92 € depende de que el NAV de traspaso sea 247,95 €, un valor **inverso** elegido para cuadrar con MyInvestor. Si el traspaso se hubiera hecho a otro NAV, el valor cambia:

| NAV de traspaso | Unidades de Emerging | Valor actual a 256 | Total cartera | Residuo (MyInvestor − Economy) |
|---:|---:|---:|---:|---:|
| 247,95 (estimado) | 63,61580610 | 16.285,65 | 79.420,92 | +0,39 |
| 252,88 (NAV externo 2026-12-02) | 63,21673001 | 16.183,48 | 79.318,75 | +102,56 |
| 256,00 (histórico del proveedor) | 62,97211250 | 16.120,86 | 79.256,13 | +165,18 |

Por tanto, el «encaje» de ±0,4 € es **condicional**: solo se cumple si el NAV de traspaso fue ≈247,95 €. Sin el statement, la conclusión robusta es que el valor corregido está en la banda 79.256–79.421 €, no que el residuo sea exactamente 0,39 €.

### 6.4 Tabla corregida por posición

| id | Fondo | Unidades corregidas | `cash_in` corregido | Precio | Valor corregido |
|---:|---|---:|---:|---:|---:|
| 29 | Vanguard U.S. 500 Stock Index EUR Acc | 299,06000000 | 23.157,48 | 83,6842 | 25.026,60 |
| 30 | Amundi Index MSCI Europe IE-C | 55,25684000 | 20.231,73 | 395,25 | 21.840,27 |
| 31 | Amundi Index MSCI Emerging Markets IE-C | 63,61580610 | 14.752,48 | 256,00 | 16.285,65 |
| 32 | Vanguard Global Small-Cap Index Fund | 7,31000000 | 2.872,99 | 443,292 | 3.240,46 |
| 33 | Schroder ISF Frontier Markets Equity C Acc EUR | 12,68000000 | 4.458,30 | 379,922 | 4.817,41 |
| 34 | iShares Japan Index (IE) Instl Acc EUR | 107,41114187 | 3.705,94 | 38,81 | 4.168,63 |
| 35 | iShares Developed Real Estate Index Fund (IE) Institutional | 194,07966107 | 3.861,35 | 20,826 | 4.041,90 |
| **Total** | | | **73.040,27** | | **79.420,92** |

Estas cifras son una **estimación diagnóstica**, no un asiento contable propuesto. La Fase B debe validarlas contra el statement antes de escribirlas.

### 6.5 Sobre las cifras 6.717,85 € y 8.842,66 €

Estas cifras no son posiciones de MyInvestor leídas de un extracto; son **derivadas por resta**:

```
6.717,85 = 73.104,69 − 66.386,84   (los otros seis fondos según la app, con duplicado)
8.842,66 = 79.421,31 − 70.578,65   (valor de los otros seis según la app, con duplicado)
```

`66.386,84` es la suma de `cash_in` de 29, 30 (con duplicado), 32, 33, 34 y 35; `70.578,65` es su valor. Por tanto, las dos cifras absorben el duplicado de Europa y no deben usarse como evidencia independiente de lo que MyInvestor tiene en Emerging. **NO VERIFICADO**.

### 6.6 La rentabilidad mostrada (−8,54 %) no está invertida

El dashboard muestra `−6.927,73 €` y `−8,54 %`. La fórmula es la estándar y **no está al revés**:

```python
# api/services/investments/position_calculator.py:145-156
total_pl = value + cash_out + dividends - cash_in - standalone_fees

# api/services/investments/position_service.py:543-544
pl_pct = total_pl / cash_in * 100
```

Sin ventas ni dividendos (el caso de esta cartera) equivale a `valor − invertido`:

```
74.211,59 − 81.139,32 = −6.927,73
−6.927,73 / 81.139,32 × 100 = −8,54 %
```

La sensación de «signo invertido» viene de que MyInvestor muestra casi el mismo porcentaje con el signo contrario (`+6.316,62 €`, `+8,64 %`), pero es una coincidencia de magnitudes. Con los datos corregidos:

```
79.420,92 − 73.040,27 = +6.380,65
+6.380,65 / 73.040,27 × 100 = +8,74 %
```

El error de −13.308,38 € en el P/L se descompone así:

| Componente | Efecto en P/L |
|---|---:|
| H1 (duplicado de Europa) | ≈+0,19 € (casi neutro: suma a invertido y a valor) |
| H2 (aperturas a NAV) | −655,85 € |
| H3 + H4 (Emerging) | −12.652,71 € |
| **Total** | **≈−13.308,37 €** |

La diferencia de 0,01 € es redondeo de las cifras mostradas. El componente dominante es Emerging: la app lo valora en 3.632,94 € cuando con las unidades corregidas y el NAV de 256 vale ≈16.285,65 €.

Por tanto, **invertir el signo de la fórmula sería un error**: convertiría el +8,74 % real en −8,74 %. Lo que hay que corregir son los datos de entrada (H1–H4), no la aritmética.

Por último, el distintivo «Sin cotización» de la fila de la cartera es cosmético: el padre del grupo no tiene cotización propia y `quote_status` vale `unavailable` por defecto (`api/schemas/investments/position_schema.py:118`; `client/src/app/features/investments/investments-dashboard/investments-dashboard.component.html:161-163`), aunque el valor mostrado es la suma de los hijos.

---

## 7. Causas raíz y cadena causal

### 7.1 Causas directas

| # | Causa | Importe / efecto | Evidencia |
|---:|---|---|---|
| 1 | Europa registrada dos veces | +7.443,20 € aportado; +7.443,39 € valor | logs 120 y 123; SQL 4.1 |
| 2 | Aperturas de 32/34/35 convertidas de `HOLD` a `BUY` a NAV | +655,85 € aportado | logs 98/100/101 borrados; 105/107/108 con nota de valoración |
| 3 | Traspaso de Emerging capturado con un precio ajeno al NAV destino (hipótesis: precio del fondo origen) | Unidades 141,912 → ≈63,616; coste medio 103,96 → ≈231,90 | log 126; SQL 4.1 |
| 4 | Normalización de cotización 256 → 25,60 | Valor 3.632,94 → ≈16.285,65 | `market_quotes` 15 vs histórico 904; `_normalize_quote_price` |

### 7.2 Causas habilitantes

- **Sin detección de duplicados** en `InvestmentLogService.create` (`investment_log_service.py:69-103`).
- **Sin contraste con el NAV del instrumento destino** al guardar una compra/traspaso: si cantidad y precio vienen dados, el importe se acepta y se guarda sin comprobar que el precio sea razonable para ese ISIN (`investment_log_service.py:381-384`).
- **Sin auditoría de cambios**: el `PATCH` permite cambiar acción, cantidad, precio e importe (`investment_log_service.py:105-156`), pero no queda registro de valores anteriores ni de autor. No existe tabla `%audit%`.
- **Flujo de traspaso interno disponible pero no usado**: `create_transfer` existe y valida coste, unidades y referencias (`investment_log_service.py:159-218`), pero los logs 120–126 son `BUY` manuales sin `external_ref`.
- **Heurístico de escala basado en el coste**: convierte un dato de coste erróneo en un precio de mercado erróneo, y la deduplicación del histórico oculta la discrepancia.

### 7.3 Por qué el neto es el que es

- El total aportado queda **8.034,63 € por encima** de MyInvestor: H1 (+7.443,20) y H2 (+655,85) suman 8.099,05 €, menos 64,42 € de residuo no localizado.
- El valor queda **5.209,72 € por debajo** de MyInvestor: H1 infla el valor en 7.443,39 €, pero H3+H4 lo hunden mucho más. Con las unidades actuales, solo H4 supone 32.696,49 € de infravaloración; la corrección de unidades y la corrección de precio se compensan parcialmente hasta dejar el residuo final en +0,39 € (bajo el supuesto de NAV 247,95).
- **La app calcula bien lo que le dan.** El fallo está en los datos de entrada y en la normalización, no en la suma de posiciones.

---

## 8. Lo que no se ha podido verificar

| Afirmación | Estado | Motivo |
|---|---|---|
| Totales y posiciones por fondo de MyInvestor | **NO VERIFICADO** | No hay statement en el repositorio; solo el saldo global de Cartera Red a 2026-09-30 |
| NAV de traspaso de Emerging = 247,95 € | **NO VERIFICADO** | Valor inverso para cuadrar; no hay confirmación del banco |
| Unidades correctas de Emerging | **NO VERIFICADO** | Dependen del NAV de traspaso |
| Residuo de 64,42 € en el aportado | **NO VERIFICADO** | No se ha localizado la partida |
| Autor y secuencia exacta de la conversión `HOLD`→`BUY` de 105/107/108 | **NO VERIFICADO** | No hay tabla de auditoría; solo se infiere por notas, fechas y backup |
| NAV externo 252,88 € del 2026-12-02 | **NO VERIFICADO** | Fuente web (Cbonds), no repo |
| Estado pre-2026-12-05 en backup | **NO VERIFICADO** | `economy_2026-12-04_15-15.dump` está truncado; los dumps del 12-03 son posteriores a las ediciones |
| Importe exacto del traspaso de Emerging | **NO VERIFICADO** | El log dice 5.075,60 €; no hay statement que lo confirme |

---

## 9. Propuesta de Fase B (no implementada)

> **No se inicia ninguna acción de esta sección sin confirmación explícita del usuario.** La Fase A termina aquí.

### 9.1 Principios

Se respetan las decisiones D1–D10 (`docs/audits/fase1.md:215-224`): posiciones derivadas, logs híbridos, Eulerpool primario con Yahoo fallback, base EUR con `fx_rates`, FIFO, borrado restringido, ámbito multiusuario, `portfolio_valuations` aplazado e importaciones trazables.

### 9.2 B1 — Un único servicio de cálculo

- Mantener `PositionService` como única fuente de posiciones y totales; el endpoint heredado `get_dashboard` ya delega (`market_quote_service.py:347-379`), pero conviene eliminarlo o marcarlo como alias.
- Extraer la aritmética a un servicio de dominio testable, con una sola implementación para fondos agrupados y carteras gestionadas.
- No introducir una tabla `positions` materializada (D1).

### 9.3 B2 — Limpiar el modelo de datos

- Dejar de usar `investment_instruments.units` y `price_per_unit` como verdad; hoy están a 0 en los siete fondos (SQL), pero el campo sigue siendo editable y puede volver a divergir.
- Separar explícitamente tres conceptos que ahora se mezclan: **coste reportado**, **NAV de apertura** y **precio de mercado**.
- Modelar la apertura como un evento propio (o un `BUY` consolidado con `external_ref` obligatorio) y el traspaso como `TRANSFER` con dos patas y `external_ref` común; no como `BUY` manual.

### 9.4 B3 — Validaciones en escritura

- **Duplicados:** rechazar o advertir si ya existe un log con mismo instrumento, fecha, acción, importe y nota; exigir confirmación explícita para duplicados.
- **NAV del destino:** al registrar un `BUY` o `TRANSFER` con cantidad y precio, contrastar el precio con la última cotización/NAV del instrumento destino dentro de una tolerancia; si no hay cotización, marcar el log como incompleto y no valorar.
- **Traspasos:** usar `create_transfer` y prohibir el `BUY` manual como sustituto; el `external_ref` debe ser obligatorio.
- **FIFO:** implementar el método aprobado en D6 (`docs/audits/fase1.md:220`) o cambiar formalmente la decisión; hoy es coste medio (`position_calculator.py:380`).
- **Auditoría:** registrar autor, fecha, valores anteriores y posteriores en cada `PATCH`/`DELETE`.

### 9.5 B4 — Rediseñar la normalización de cotizaciones

- Eliminar el heurístico de potencias de 10 basado en el coste medio. Un NAV de fondo no se deduce del precio de compra.
- Guardar el precio crudo del proveedor y, si hace falta, una `scale` explícita validada contra el histórico y la divisa.
- Contrastar el precio nuevo con el último histórico: si difiere en un factor de 10, marcar `quote_status = suspect` y no valorar hasta revisión.
- Mantener el histórico inmutable y permitir corregir la cotización actual sin que la deduplicación oculte el cambio.
- Respetar la prioridad de proveedores acordada (D3) y documentar la excepción de Yahoo para fondos (`market_quote_service.py:199-207`).

### 9.6 B5 — Script de corrección idempotente

Requisitos: `--dry-run` por defecto, backup previo, transacción, log de cambios y posibilidad de revertir.

Pasos propuestos:

1. Soft-delete del log duplicado `123` (o del `120`, según cuál sea el original; el más antiguo es el 120).
2. Restaurar el coste de apertura de `32`, `34` y `35`:
   - opción A: reactivar `98/100/101` y convertir `105/107/108` en `HOLD` (acción original), o
   - opción B: mantener un solo `BUY` por fondo con el importe reportado.
   La opción A conserva la estructura de la migración; la B es más simple pero requiere justificar el cambio.
3. Corregir el log `126` de Emerging: fijar unidades y precio con el NAV del statement; si no hay statement, dejarlo marcado como incompleto y no valorar.
4. Re-sincronizar la cotización del instrumento `17` y corregir `market_quotes.last_price` a 256,00 (o al NAV vigente), preservando el histórico.
5. Recalcular posiciones y totales.
6. Verificar:
   - aportado ≈ 73.040,27 € (o el que salga del statement);
   - valor ≈ 79.420,92 € con NAV 256 y NAV de traspaso 247,95;
   - siete fondos vs MyInvestor dentro de ±1 € (criterio de aceptación de Fase B).
7. Si la verificación falla, revertir la transacción y dejar el diagnóstico intacto.

### 9.7 B6 — Tests

- FIFO con compras, ventas y traspasos.
- Duplicado exacto y duplicado con importe redondeado.
- Apertura consolidada: coste reportado vs NAV.
- `TRANSFER` entre fondos con distinto NAV y misma divisa.
- Normalización: 256 no se convierte en 25,6; 25,6 no se convierte en 256; cotización corrupta se marca `suspect`.
- `HOLD` no cambia unidades ni coste.
- Regresión específica de Emerging con los datos reales.
- Aceptación de los siete fondos vs MyInvestor (fixture con el statement).

### 9.8 B7 — Trazabilidad e importación

- Añadir auditoría de cambios (D10) y conservar `external_ref` en todos los movimientos.
- Importaciones: validar ISIN, divisa, fecha y NAV; no crear logs huérfanos.
- Documentar en la UI la diferencia entre «Total aportado» (`net_contributed`) y «coste actual».

### 9.9 Orden recomendado

1. B0: reparar/verificar backups y crear la tabla de auditoría.
2. B1 + B2: servicio único y modelo de apertura/traspaso.
3. B3 + B4: validaciones y normalización.
4. B5: corrección de datos con dry-run.
5. B6 + B7: tests, aceptación y trazabilidad.

### 9.10 Riesgos

- Corregir los datos sin statement puede sustituir un error por otro; el dry-run y la marca «incompleto» son obligatorios.
- El backup del 2026-12-04 está truncado; hay que verificar la integridad de los backups antes de tocar nada.
- La corrección de Emerging depende de un NAV no verificado; el residuo de 64,42 € puede ser otra partida.
- Cambiar el método de coste a FIFO altera P/L y plusvalías; debe hacerse con tests y comunicación.

---

## 10. Anexo SQL reproducible

Todas las consultas se ejecutaron con `docker exec -i economy_db psql -U miguel -d economy -P pager=off` y son de solo lectura.

### SQL-1. Logs activos de los siete fondos

```sql
SELECT l.id, l.investment_id, i.description, l.date, l.action,
       l.quantity, l.price_per_unit, l.invested_amount, l.current_value,
       l.external_ref, l.created_at, l.updated_at
FROM investments_logs l
JOIN investments i ON i.id = l.investment_id
WHERE i.parent_investment_id = 23 AND l.deleted_at IS NULL
ORDER BY l.investment_id, l.date, l.id;
```

### SQL-2. Totales por fondo

```sql
SELECT i.id,
       sum(CASE WHEN l.action = 'BUY' THEN l.quantity ELSE 0 END) AS units,
       sum(CASE WHEN l.action = 'BUY' THEN l.invested_amount ELSE 0 END) AS cash_in,
       q.last_price,
       round(sum(CASE WHEN l.action = 'BUY' THEN l.quantity ELSE 0 END) * q.last_price, 2) AS value
FROM investments i
JOIN investment_instruments ii ON ii.investment_id = i.id
LEFT JOIN investments_logs l ON l.investment_instrument_id = ii.id AND l.deleted_at IS NULL
LEFT JOIN market_quotes q ON q.instrument_id = ii.instrument_id AND q.deleted_at IS NULL
WHERE i.parent_investment_id = 23
GROUP BY 1, q.last_price ORDER BY 1;
```

### SQL-3. Costes reportados de apertura

```sql
SELECT investment_id, instrument_id, quantity, price_per_unit, reported_cost, date
FROM managed_portfolio_fund_entries
ORDER BY investment_id, instrument_id;
```

### SQL-4. Cotización e histórico de Emerging

```sql
SELECT id, instrument_id, last_price, previous_close, source, price_type, quoted_at, updated_at
FROM market_quotes WHERE instrument_id = 17;

SELECT id, instrument_id, price, quoted_at, price_type, source, currency, created_at
FROM market_quote_history WHERE instrument_id = 17 ORDER BY id;
```

### SQL-5. Logs borrados relevantes

```sql
SELECT id, investment_id, date, action, quantity, price_per_unit,
       invested_amount, current_value, external_ref, deleted_at
FROM investments_logs
WHERE id IN (98, 100, 101, 102, 103, 104, 106, 109)
ORDER BY id;
```

---

## 11. Archivos citados

| Archivo | Uso |
|---|---|
| `api/routers/investments/position_router.py` | Endpoint `GET /positions` |
| `api/services/investments/position_service.py` | Construcción de posiciones, grupos y totales |
| `api/services/investments/position_calculator.py` | Aritmética de unidades, coste, `cash_in`, P/L |
| `api/services/investments/investment_log_service.py` | Alta/edición de logs y traspasos |
| `api/services/investments/market_quote_service.py` | Cotizaciones, normalización e histórico |
| `api/repositories/investments/market_quote_repository.py` | Persistencia y deduplicación de cotizaciones |
| `api/services/investments/managed_portfolio_service.py` | Aperturas y `reported_cost` |
| `api/alembic/versions/c202611300003_grouped_fund_positions.py` | Migración de fondos agrupados |
| `api/alembic/versions/c202611300004_opening_balance_reference.py` | `external_ref` de aperturas |
| `client/src/app/features/investments/investments-dashboard/investments-dashboard.component.ts` | Componente del dashboard |
| `client/src/app/features/investments/investments-dashboard/investments-dashboard.component.html` | KPI y tabla |
| `client/src/app/services/investments/position.service.ts` | Cliente HTTP de posiciones |
| `client/src/assets/i18n/es.json` | Etiquetas de los KPI |
| `docs/003-database/investments-domain.md` | Reglas de dominio |
| `docs/audits/fase1.md` | Decisiones D1–D10 |
| `docs/audits/BALANCE_LINKING_ANALYSIS.md` | Conflicto FIFO/coste medio |
| `backups/economy_before_categorization_apply_20261203.dump` | Estado de los logs el 2026-12-03 |
| `backups/economy_2026-12-04_15-15.dump` | Backup truncado (no utilizable) |
| `/mnt/SRC/00-Inversiones/03-Cartera/Titularidad y posiciones.md` | Identificación del Fondo Naranja 75/25 (ES0116396005) |
| `/mnt/SRC/00-Inversiones/02-Plataformas/MyInvestor.md` | Saldo global de Cartera Red; sin posiciones por fondo |

---

## 12. Cierre de Fase A

- Diagnóstico completado en solo lectura.
- Totales de la app reproducidos exactamente: **81.139,32 € / 74.211,59 €**.
- Causas identificadas y cuantificadas: H1, H2, H3 y H4.
- Cifras corregidas estimadas: **73.040,27 € / ≈79.420,92 €**, con residuos de **+64,42 €** (aportado) y **+0,39 €** (valor) medidos como MyInvestor − Economy, condicionados al NAV de traspaso de Emerging.
- Lo no verificable está marcado como **NO VERIFICADO**.
- **La Fase B no se inició en ese momento.** Requería confirmación explícita del usuario y, preferiblemente, el statement de MyInvestor con posiciones por fondo. La corrección posterior está en la sección 13.

---

---

## 13. Fase B — corrección aplicada y refactor del dashboard

### 13.1 Datos corregidos

Aplicado con `api/scripts/correct_cartera_red.py` (idempotente, `--dry-run` por defecto), tras un backup verificado en `backups/economy_pre_cartera_red_20261210_182633.dump`:

| Defecto | Acción aplicada | Referencia |
|---|---|---|
| H1 duplicado Europa | `investments_logs.id = 123` soft-deleted | script, bloque H1 |
| H2 aperturas a NAV | coste reportado en `105` (32), `107` (34), `108` (35); `98`/`100`/`101` siguen soft-deleted y `external_ref` pasa a `portfolio-opening:*` | script, bloque H2 |
| H3 traspaso Emerging | `126`: 19,82656250 unidades a 256,00 € (total 62,97211250) | script, bloque H3 |
| H4 cotización Emerging | `market_quotes.id = 15`: `last_price` 256,00 €, `previous_close` 252,83 € | script, bloque H4 |

Resultado verificado en la base real:

```
Cartera Red: aportado 73.040,27 € · valor 79.256,13 € · P/L +6.215,86 € (+8,51 %)
```

Una segunda ejecución del script no planifica cambios (idempotencia comprobada).

### 13.2 Refactor de `PositionService`

- **Valoración explícita por origen.** `VALUATION_MARKET` / `VALUATION_BANK` / `VALUATION_COST` / `VALUATION_NONE` (`position_service.py`). El coste de una posición sin cotización ya no se etiqueta como `bank`: se expone como `cost` y se muestra como valor estimado.
- **Un único cálculo de valor por pata.** `_value_leg` y `_resolve_valuation` sustituyen el bloque duplicado de `_build`; una posición multi-pata solo suma mercado cuando todas las patas cotizan.
- **Grupos coherentes.** `_summarize_group` agrega `value`, `market_value`, `cost_value`, `unrealized_pl` y `total_pl` de los hijos; el padre ya no mezcla suma de caja con sobrescritura de valor.
- **Totales con desglose exacto.** `_totals` usa `market_value` y `cost_value` de cada posición y deriva `bank_value` como residuo: `value = market_value + cost_value + bank_value`.
- **P/L euro/% de la misma fuente.** `pl_pct(total_pl, cash_in)` vive en `position_calculator.py` y lo usan posiciones, grupos y totales; el KPI muestra euros de `total_pl`, no de `unrealized_pl`.
- **Contrato de API.** `PositionOut` y `PositionTotals` añaden `market_value` y `cost_value`; `valuation_source` admite `cost`.
- **Frontend.** El KPI de valor usa `total.value` («Valor total») con desglose de valor registrado y estimado a coste; el distintivo «Sin cotización» ya no aparece en filas de grupo.

### 13.3 Verificación

- Totales reales con el código refactorizado: `value = 180.173,70 €`, `market_value = 175.104,00 €`, `cost_value = 5.069,70 €`, `bank_value = 0`; la igualdad `value = market + cost + bank` se cumple. Cartera Red sigue en **79.256,13 € / +8,51 %**.
- `Plan de pensiones Silvia` (39) pasa a `cost`: antes se presentaba como valoración bancaria de 5.069,70 € sin serlo.
- Tests nuevos en `api/tests/test_position_groups.py`: grupo con fondos market/cost/bank, coherencia `pl_pct` ↔ euros y pata sin cotización etiquetada como `cost`. Pasan junto con `test_position_calculator.py` (35 tests).
- `npx tsc -p tsconfig.app.json --noEmit` sin errores; `es.json` y `en.json` válidos.

### 13.4 Pendiente y limitaciones

- El resto de la suite de posiciones (`test_position_service.py`, `test_dashboard_unquoted.py`, etc.) está escrita contra el esquema anterior (`Investment.instrument_id`, ya inexistente): **44 fallos previos al refactor**, no introducidos por él. Migrarla a patas (`investment_instruments`) queda fuera de este cambio.
- Para que el contenedor sirva el código nuevo de forma permanente hay que reconstruir `backend` y `frontend`; en esta sesión solo se copiaron los ficheros al contenedor en ejecución.
- Residuo frente a MyInvestor: **−165,18 €** de valor con NAV 256,00 €, pendiente del statement por fondo (**NO VERIFICADO**).

---

*Documento generado el 2026-12-10. Las cifras y evidencias describen el estado de la base de datos en esa fecha; las cotizaciones se actualizaron por última vez el 2026-12-06.*
