# Análisis de enlazado: saldos, ahorro, inversiones, ingresos y gastos

## 0. Alcance, método y criterio de evidencia

> **Estado posterior a este análisis:** se implementó la fase 1 de saldos. `account_balance_logs` queda reservado a checkpoints (`opening_balance`, `statement_balance`, `manual_adjustment`). Los ingresos, gastos y depósitos no crean nuevos logs; se recalculan desde sus tablas después del último checkpoint. Las cifras históricas de este documento describen la BD antes de esa implementación y no han sido reescritas.
>
> **Decisión posterior:** la tabla `savings_logs`, su API y su pantalla se retiraron por redundantes. Los depósitos a plazo se mantienen en `savings`; sus efectos de caja se recalculan desde apertura/vencimiento.

Este documento analiza el estado real de Economy. No implementa cambios, no crea migraciones y no escribe en PostgreSQL.

La evidencia procede de:

- código, ORM y migraciones del repositorio;
- estructura real consultada con `information_schema` y catálogos PostgreSQL;
- consultas ejecutadas dentro de `BEGIN READ ONLY`;
- comparación con `docs/003-database/er.sql`, que no coincide completamente con la BD actual.

Cada afirmación factual se apoya en una ruta y línea, en columnas de una tabla o en un resultado SQL identificado como `SQL-Rn`. Cuando los datos no prueban la intención de una operación, se escribe `NO VERIFICADO`.

> **Advertencia de interpretación:** los nombres, importes y descripciones de operaciones permiten proponer traspasos, pero solo el usuario puede confirmar si una operación concreta era suya.

## 1. Resumen ejecutivo

1. Economy necesita una sola fuente: los movimientos; el saldo no debe mantenerse como un segundo dato independiente. Hoy `accounts.balance` sí se persiste y se edita manualmente (`api/models/finance/account_model.py:18`; `api/services/finance/account_service.py:69`).
2. Los 626 movimientos activos —533 gastos y 93 ingresos— no actualizan el saldo de cuenta al importarse (`api/services/imports/import_service.py:119`; `SQL-R1`).
3. Los traspasos internos deben conservar las dos patas para calcular saldos, pero ambas deben quedar fuera de ingresos y gastos; `ignore_in_analysis` ya sirve para excluirlas (`api/repositories/summaries/summary_repository.py:46`, `api/repositories/summaries/summary_repository.py:68`).
4. Para ING → Trade Republic: la salida de ING y la entrada de caja de Trade Republic son una sola operación enlazada. Si solo se importa ING, Economy puede proponer y crear la contraparte en Trade Republic con una confirmación (`SQL-R5`; propuesta de este documento).
5. Comprar un ETF reduce la caja del bróker y aumenta la posición; no es un gasto. Vender hace lo inverso y tampoco es ingreso ordinario (`api/services/investments/position_calculator.py:236`).
6. El saldo de Trade Republic debe ser calculado como saldo inicial de caja + entradas/dividendos/ventas - compras/comisiones/salidas, sin importar movimientos bancarios ordinarios allí.
7. Un ahorro ordinario asociado a una cuenta no es otro activo si su dinero ya está incluido en esa cuenta; hoy suma 27.218,68 € sin mover saldo ni tener logs (`SQL-R1`, `SQL-R2`; `api/services/savings/saving_service.py:31`).
8. Un depósito a plazo sí es un activo separado: el principal abandona la cuenta; hoy hay 17.610,69 € depositados (`SQL-R2`; `api/services/savings/saving_service.py:49`).
9. Hay 3 cuentas con descuadre >0,01 € frente a `saldo inicial + movimientos posteriores`; además, 3 cuentas con movimientos no tienen una conciliación fiable de extracto (`SQL-R3`).
10. Hay 7 gastos probables de traspaso interno por 6.478,61 €, todos incluidos en análisis; no hay aún un enlace transfer-source/target (`SQL-R4`).
11. Solo 6 de 30 patas de inversión están valorables con cotizaciones disponibles y 0 filas de FX; el patrimonio total en EUR no puede certificarse todavía (`SQL-R2`, `SQL-R6`).
12. La fórmula recomendada es `efectivo conciliado + depósitos activos + inversiones valoradas + otros activos - deudas`, excluyendo ahorro ordinario y evitando sumar el saldo total de un bróker a sus posiciones (`propuesta`).
13. Se recomienda la opción B intermedia: enlaces reversibles entre movimientos/logs, creación de contraparte, conciliación por importación y sin rediseñar todo el dominio.
14. El resultado esperado es una tabla patrimonial y gráficas con cuatro componentes claros, y cada traspaso con cero impacto en ingresos, gastos y patrimonio.

## 2. Modelo actual

### 2.1 Diagrama del estado actual

```mermaid
erDiagram
    BANK ||--o{ ACCOUNT : tiene
    USER }o--o{ ACCOUNT : account_users
    ACCOUNT ||--o{ ACCOUNT_BALANCE_LOG : registra
    ACCOUNT ||--o{ EXPENSE : "movimiento negativo"
    ACCOUNT ||--o{ INCOME : "movimiento positivo"
    EXPENSE }o--|| EXPENSE_CATEGORY : categoria
    INCOME }o--|| INCOME_CATEGORY : categoria

    ACCOUNT ||--o{ SAVING : asocia
    SAVING ||--o{ SAVING_LOG : "solo ahorro ordinario"

    ACCOUNT ||--o{ INVESTMENT : contiene
    INVESTMENT }o--|| INVESTMENT_CATEGORY : categoria
    INVESTMENT ||--o{ INVESTMENT_INSTRUMENT : patas
    INVESTMENT ||--o{ INVESTMENT_LOG : movimientos
    INVESTMENT_INSTRUMENT ||--o{ INVESTMENT_LOG : "opcionalmente"
    INSTRUMENT ||--o{ INVESTMENT_INSTRUMENT : catalogo
    INSTRUMENT ||--o| MARKET_QUOTE : cotiza
```

Estructura general observada en `api/models/finance/account_model.py:7`, `api/models/expenses/expense_model.py:18`, `api/models/incomes/income_model.py:8`, `api/models/savings/saving_model.py:8`, `api/models/investments/investment_model.py:8` y `api/models/investments/investment_log_model.py:15`.

### 2.2 Entidades y campos relevantes

| Entidad | Campos relevantes | Qué guarda hoy | ¿Saldo/cantidad derivado? | Evidencia |
|---|---|---|---|---|
| `accounts` | `balance`, `currency`, `bank_id`, `import_origin_id`, `import_profile_id` | Un saldo absoluto persistido y relaciones de importación | No; editable manualmente | `accounts.balance` (`api/models/finance/account_model.py:18`), `SQL-R7` |
| `account_balance_logs` | `date`, `balance_before`, `amount`, `balance_after`, `source`, `reference_id` | Apertura, ajuste o cambio de saldo | Sí, solo por evento registrado | `api/models/finance/account_balance_log_model.py:7`; `SQL-R2` |
| `expenses` | `date`, `amount`, `account_id`, `ignore_in_analysis`, `dedup_hash` | Salida de una cuenta | El importe del movimiento, no un saldo | `api/models/expenses/expense_model.py:18`; `api/services/imports/import_service.py:163` |
| `incomes` | `date`, `amount`, `account_id`, `ignore_in_analysis`, `dedup_hash` | Entrada en una cuenta | El importe del movimiento, no un saldo | `api/models/incomes/income_model.py:8`; `api/services/imports/import_service.py:227` |
| `savings` ordinario | `amount`, `account_id`, `is_term_deposit=false` | Un importe objetivo/registrado por cuenta | `amount` se recalcula desde `savings_logs`, pero no altera cuenta | `api/services/savings/saving_log_service.py:26`, `api/services/savings/saving_log_service.py:104` |
| `savings` depósito | principal, plazo, TAE, impuestos, vencimiento | Activo no líquido | Principal + vencimiento guardados/calculados | `api/models/savings/saving_model.py:8`; `api/services/savings/saving_service.py:166` |
| `investments` | descripción, fecha, moneda, cuenta, categoría | Contenedor lógico de una posición | No guarda unidades ni dinero | `api/models/investments/investment_model.py:8` |
| `investment_instruments` | inversión, instrumento, unidades/precio heredados | Patas del producto | Las nuevas unidades se derivan de logs | `investment_instruments.units`; `docs/er-inversiones.md:56`, `docs/er-inversiones.md:123` |
| `investments_logs` | acción, unidades, precio, comisión, `invested_amount`, `current_value`, `external_ref` | Compra, venta, depósito, traspaso de unidades, valoración | Unidades y métricas se calculan de estos logs | `api/models/investments/investment_log_model.py:19`; `api/services/investments/position_calculator.py:236` |
| `market_quotes` | `last_price`, moneda, fuente, fecha | Cotización actual | Sí se usa como valor externo de mercado | `market_quotes.last_price`; `api/services/investments/position_service.py:204` |
| `fx_rates` | divisa base/objetivo, tasa, fecha, fuente | Conversión a EUR | Existe la tabla, pero no contiene filas reales | `fx_rates.rate`; `SQL-R6` |

### 2.3 Qué se guarda y qué se calcula

#### Cuenta bancaria o de caja

Hoy:

- el saldo está en `accounts.balance` (`api/models/finance/account_model.py:18`);
- un ajuste manual del saldo genera un `account_balance_log` (`api/services/finance/account_service.py:69`);
- importar ingresos/gastos crea filas en esas tablas, pero no modifica `accounts.balance` (`api/services/imports/import_service.py:119`);
- solo abrir/cancelar/vencer depósitos toca directamente el saldo en `SavingService` (`api/services/savings/saving_service.py:31`, `api/services/savings/saving_service.py:139`, `api/services/savings/saving_service.py:166`).

Por tanto, hoy no puede afirmarse que `accounts.balance = saldo inicial + movimientos`. Debe conciliarse una sola vez y después derivarse.

#### Inversión

El contenedor `investments` no guarda valor; los logs sí guardan operaciones. El servicio calcula unidades, coste medio, flujos, dividendos y P/L (`api/services/investments/position_calculator.py:114`, `api/services/investments/position_calculator.py:236`).

El valor patrimonial preferente es unidades × cotización. Si no hay mercado para una pata, puede usarse una valoración `hold` del extracto (`api/services/investments/position_service.py:220`). Si no hay ninguna, se muestra no valorado, no cero.

#### Ahorro ordinario

Un ahorro normal no reduce la cuenta al crearse (`api/services/savings/saving_service.py:31`). Sus logs pueden recalcular `saving.amount` (`api/services/savings/saving_log_service.py:104`), pero:

- hoy existen 0 `savings_logs` (`SQL-R1`);
- los 3 importes ordinarios suman 27.218,68 € (`SQL-R2`);
- uno coincide conceptualmente con el saldo previo del ingreso manual que precede a la apertura de dos depósitos; por ello es muy probable que sea una copia, no un activo nuevo (`SQL-R2`, `NO VERIFICADO` sobre intención).

Conclusión de producto: `savings` ordinario debe usarse como objetivo/etiqueta, no como componente patrimonial adicional.

#### Depósito a plazo

Sí tiene semántica de traspaso de forma:

1. quita principal de la cuenta (`api/services/savings/saving_service.py:49`);
2. deja el principal en `savings` hasta vencimiento (`savings.is_term_deposit`);
3. al vencer, devuelve principal + interés neto a la cuenta (`api/services/savings/saving_service.py:191`).

Los 2 depósitos activos tienen 17.610,69 € de principal y 96,29 € de interés neto previsto (`SQL-R2`).

### 2.4 Cómo funcionan hoy ingresos/gastos y análisis

Los resúmenes filtran `ignore_in_analysis=false` tanto para gasto como para ingreso (`api/repositories/summaries/summary_repository.py:46`, `api/repositories/summaries/summary_repository.py:68`). Esto permite:

- marcar las dos patas de un traspaso como `ignore_in_analysis=true`;
- seguir conservándolas para calcular saldos;
- no contarlas en ingresos/gastos.

El importador acepta la bandera y la persiste (`api/services/imports/import_service.py:69`, `api/services/imports/import_service.py:81`). El panel de revisión ya permite marcar una fila como no analizable (`client/src/app/features/import/preview/import-preview/import-preview.component.ts:389`), aunque actualmente no enlaza automáticamente dos filas.

## 3. Resultados de los 6 escenarios

> Definición de “acción manual”: una confirmación de negocio. Rellenar varios campos en el mismo diálogo cuenta como una acción; seleccionar archivo e importar se cuenta como una acción si requiere intervención.

### 3.1 Tabla comparativa

| Escenario | Situación actual | Efecto actual en saldo/ahorro/inversión/patrimonio | Efecto actual en mes | Acciones actuales | Propuesta sencilla |
|---|---|---|---|---|---|
| **a) ING 1.000 € → cuenta/hucha propia** | Si existe como cuenta, el extracto de ING crea un gasto; la entrada de la otra cuenta no se vincula. Si se usa `Saving`, el importe no mueve la cuenta (`api/services/savings/saving_service.py:31`). | ING puede no bajar si solo se usa ahorro; la hucha no recibe nada automático. Patrimonio se puede duplicar. | La salida se cuenta como gasto si `ignore_in_analysis=false`; el destino, si existe como ingreso, se cuenta como ingreso. | 2-4: importar, marcar ignorado, crear/confirmar contraparte, ajustar saldo. | 1 clic al detectar cuenta propia: crear/enlazar salida y entrada, ambas ignoradas y ambas incluidas en saldo. |
| **b) ING 1.000 € → Trade Republic → ETF** | ING puede importarse, pero hoy no existe perfil Trade Republic (`SQL-R5`). La compra se registra aparte como `BUY` en `investments_logs` (`api/services/investments/investment_log_service.py:67`). | ING no cambia automáticamente; caja TR no recibe el traspaso; la compra aumenta posición, pero no descuenta caja TR. | La salida de ING puede figurar como gasto. La compra puede figurar en el total de inversión, no en gasto (`api/repositories/summaries/summary_repository.py:91`). | 3-4: importar ING, excluir, crear contraparte/ajustar TR, crear compra. | 2 como máximo: confirmar el traspaso; confirmar la compra/importación. Si ambas se detectan juntas, 0-1. |
| **c) Abrir depósito 1.000 € y vencer con interés** | Un diálogo de ahorro con `is_term_deposit=true` descuenta la cuenta y calcula capital/intereses; al vencer, agrega principal + neto (`api/services/savings/saving_service.py:31`, `api/services/savings/saving_service.py:166`). | Apertura: caja -1.000 €, depósito +1.000 €, patrimonio estable. Vencimiento: depósito 0, caja + principal+neto, patrimonio aumenta por interés. | El vencimiento no crea hoy un `income`; el interés queda en `savings.net_interest`. | 1 al abrir; 0 al cobrar si se procesa. | Mantener el flujo. Mostrar el interés como rendimiento recibido al vencer, enlazado al depósito. |
| **d) Dividendo o interés** | El cálculo Python soporta `DIVIDEND`, y la ORM tiene `DIVIDEND`/`INTEREST`, pero PostgreSQL solo admite BUY/SELL/TRANSFER/DEPOSIT/WITHDRAW/HOLD (`api/models/core/enums.py:44`; `SQL-R6`). Un ingreso bancario sí puede entrar en `incomes`. | Puede aumentar caja si se importa, pero no enlazarse con posición. Un `DIVIDEND` standalone no está verificado como persistible. | Puede contarse como ingreso bancario; puede faltar en rentabilidad de inversión. | 1-2, según origen. | 1 clic al detectar ingreso del bróker: entrada en caja + log de inversión enlazados, sin duplicar. |
| **e) Comisión de bróker** | Se admite `fees` dentro de BUY/SELL y afecta coste/rentabilidad (`api/services/investments/position_calculator.py:272`). `FEE` standalone tiene la misma incompatibilidad de enum (`SQL-R6`). Caja no cambia automáticamente. | Posición/coste sí registra comisión; caja del bróker puede quedar incorrecta. | Si se importa como gasto, cuenta en gasto y posiblemente duplica el coste de la compra. | 1-2. | Si acompaña compra/venta, forma parte de esa acción. Si es autónoma, 1 movimiento de caja/inversión enlazado. |
| **f) Vender posición y devolver dinero a cuenta** | El log SELL reduce unidades y registra salida de inversión; no acredita la cuenta (`api/services/investments/position_calculator.py:286`). Si se importa el dinero, aparece como ingreso. | Posición baja; caja no sube automáticamente; patrimonio puede bajar incorrectamente hasta ajustar. | Venta puede figurar como ingreso ordinario si se importa sin enlace. | 2-3. | 1 operación: venta aumenta caja TR, reduce posición y registra ganancia/pérdida. No es ingreso operativo. |

### 3.2 Tu flujo ING → Trade Republic → ETF, explicado paso a paso

#### Paso 1: llega el traspaso en ING

Si el archivo contiene “-1.000 € a Trade Republic”, Economy propone:

| Cuenta | Cambio en caja | Tipo económico |
|---|---:|---|
| ING | -1.000 € | traspaso interno |
| Trade Republic caja | +1.000 € | traspaso interno |

Efectos:

- saldo ING: -1.000 €;
- saldo TR caja: +1.000 €;
- patrimonio: 0 € de cambio;
- ingresos/gastos del mes: 0 €.

El almacenamiento actual puede seguir usando una fila de `expenses` para la salida y una de `incomes` para la entrada, siempre que compartan enlace y `ignore_in_analysis=true`.

#### Paso 2: Trade Republic compra el ETF

La operación BUY produce dos efectos atómicos:

| Componente | Cambio |
|---|---:|
| Caja Trade Republic | -1.000 € menos comisión |
| Posición ETF | +unidades al coste total |
| Valor de mercado | se obtiene después por cotización |
| Ingresos/gastos | 0 € |

No hace falta crear un gasto del bróker. El log BUY ya es la evidencia del cambio de efectivo.

#### Paso 3: saldo visible

Sin compra:

`saldo TR = saldo inicial + 1.000 €`

Con compra completa:

`saldo TR = saldo inicial`

`posición ETF ≈ 1.000 € valor de mercado`

Así no tienes que mantener “saldo Trade Republic”, “dinero transferido” y “ETF” manualmente como tres números independientes.

## 4. Datos reales

### 4.1 Volumen del sistema

| Métrica | Resultado | Evidencia |
|---|---:|---|
| Cuentas activas | 19 | `SQL-R1` |
| Movimientos activos | 626 | 533 gastos + 93 ingresos, `SQL-R1` |
| Gastos activos en análisis | 533, 43.694,29 € | `expenses.deleted_at IS NULL`, `SQL-R1` |
| Ingresos activos | 93 | `SQL-R1` |
| Movimientos ignorados en análisis | 0 | `SQL-R1` |
| Ahorros | 5: 3 ordinarios + 2 depósitos | `SQL-R2` |
| Ahorro ordinario | 27.218,68 € | `SQL-R2` |
| Principal en depósitos activos | 17.610,69 € | `SQL-R2` |
| Interés neto previsto | 96,29 € | `SQL-R2` |
| Logs de ahorro | 0 | `SQL-R1` |
| Posiciones activas | 18 (20 filas totales) | `SQL-R1` |
| Patas | 30 | `SQL-R1` |
| Logs de inversión | 39 | `SQL-R1` |
| Patas con cotización compatible | 6/30, 38.834,75 € | `SQL-R6` |
| Filas FX | 0 | `SQL-R6` |

### 4.2 Traspasos probables y clasificación actual

#### Resultado semántico estricto

Siete gastos contienen `Movimiento ING` hacia el titular de la cuenta, por 6.478,61 €, y no tienen una entrada emparejada en los datos (`SQL-R4`).

Todos los 7:

- están en cuentas ING;
- están clasificados como `Tarjeta ING`;
- tienen `ignore_in_analysis=false`.

Por tanto, hoy elevan el gasto analizado en 6.478,61 €, un 14,83 % del gasto activo de 43.694,29 €, si la clasificación como traspaso se confirma (`SQL-R4`; intención final `NO VERIFICADA`).

#### Prueba de heurística por pares

Regla: mismo importe, cuentas distintas, diferencia ≤3 días.

Resultado:

- 3 pares;
- 0 con semántica de ambas patas compatible que pueda demostrarse desde DB;
- 2 pares son claramente colegio de 15 € frente a Bizum de garaje;
- 1 par es “Movimiento ING 100 €” frente a una anulación Carrefour de 100 €.

Estimación conservadora:

- precisión aparente si se autoacepta solo por importe/fecha: **0/3 confirmables**;
- falso positivo: 3/3 bajo revisión semántica;
- falso negativo frente a los 7 traspasos probables unilaterales: **7/7**.

Conclusión: importe + fecha puede sugerir, pero no debe aceptar automáticamente.

#### Palabra genérica “transferencia”

Se encontraron 56 filas con términos genéricos. Solo 7 tienen el patrón fuerte `Movimiento ING`/titular propio; 49 serían ruido o pagos reales en una aceptación automática. Eso equivale a 87,5 % de falsos positivos si se aceptase solo “transferencia” (`SQL-R4`).

#### Trade Republic

No hay ninguna descripción histórica con `Trade Republic` y no existe un `import_profile` de Trade Republic (`SQL-R4`, `SQL-R5`). La parte de heurística basada en ese texto queda **NO VERIFICADA** con el histórico actual, aunque es válida como señal futura.

#### Reintegros en efectivo

Existen 10 reintegros por 2.170,00 € (`SQL-R4`). No se tratarán como traspaso interno salvo que el usuario cree una cuenta/cartera de efectivo; si no, son gasto para patrimonio bancario aunque el efectivo físico siga existiendo fuera del modelo.

### 4.3 Saldo y descuadres

Se recomputó:

`saldo de prueba = primer opening_balance de account_balance_logs + ingresos - gastos desde esa fecha`

Solo tres cuentas tienen movimientos posteriores a la apertura:

| Cuenta | Saldo declarado | Flujo posterior | Saldo derivado de prueba | Descuadre | Evidencia |
|---|---:|---:|---:|---:|---|
| ING Común | 1.090,89 € | -17.485,08 € | -16.394,19 € | -17.485,08 € | `SQL-R3` |
| ING Silvia | 2.261,13 € | +5.010,98 € | 7.272,11 € | +5.010,98 € | `SQL-R3` |
| ING Miguel | 1.017,95 € | +13.613,52 € | 14.631,47 € | +13.613,52 € | `SQL-R3` |

El descuadre no prueba que el saldo bancario esté mal: prueba que `accounts.balance` no está reconciliado con las filas posteriores. La fecha `opening_balance` proviene de la creación/importación histórica, no de un extracto fiable (`api/alembic/versions/c202612040002_account_balance_history.py:52`).

Actualmente:

- 19 cuentas tienen una apertura;
- solo ING Naranja Miguel tiene además 1 ajuste manual y 2 movimientos de depósito;
- 16 cuentas no tienen movimientos importados y, por tanto, no pueden recalcularse sin una apertura y un extracto (`SQL-R2`).

### 4.4 Conciliación necesaria

Para que el saldo coincida con 0,01 €:

1. elegir un saldo real del extracto y su fecha;
2. guardar apertura/conciliación;
3. aplicar desde esa fecha todas las entradas, salidas, traspasos, compras, ventas, dividendos, comisiones y depósitos;
4. comparar último saldo calculado con último saldo declarado;
5. si difiere, mostrar diferencia y sugerir una fila faltante, duplicada o transferencia no enlazada;
6. no “corregir” silenciosamente la diferencia: exigir un ajuste con nota.

El CSV/Excel debe incluir saldo final por extracto. Hoy el UI puede detectar una cadena de saldo cuando la columna existe (`client/src/app/features/import/excel/excel-import.component.ts:442`), pero no la persiste al backend (`client/src/app/features/import/excel/excel-import.component.ts:480`); además, el perfil ING real no tiene columna `balance` (`SQL-R5`).

### 4.5 Patrimonio: riesgo real de doble conteo

Componentes visibles:

| Componente | Importe observado | Riesgo |
|---|---:|---|
| Todos los saldos EUR de cuentas | 228.885,97 € | Puede mezclar caja con valor total de cartera |
| Saldos de 7 cuentas EUR con posiciones | 47.445,24 € | Semántica no verificada: caja, valor de cuenta o mezcla |
| Ahorro ordinario | 27.218,68 € | Probable duplicado de cuentas |
| Principal de depósitos | 17.610,69 € | Ya se descontó de cuenta, por tanto es componente separado válido |
| Inversiones con cotización disponible | 38.834,75 € | Solo 6/30 patas; parcial |
| Patas sin cotización | 24 | Patrimonio incompleto si se usa solo mercado |
| Cuenta BTC | 0,30168392 BTC | Difiere de la posición calculada (0,29994643 BTC) y carece de FX |

Fuente: `SQL-R2`, `SQL-R6`.

La suma ingenua `cuentas + ahorro ordinario + depósitos + inversiones conocidas` daría 312.550,09 €, pero **no es patrimonio válido**: no incluye 24 patas sin valor, puede duplicar ahorro y puede duplicar posiciones/caja de bróker. El valor exacto actual es `NO VERIFICADO`.

El mecanismo recomendado evita doble conteo por definición:

1. `accounts.balance` significa **solo caja disponible**;
2. un depósito activo se suma una vez;
3. una posición se suma una vez por valor de mercado/declarado;
4. el saldo total de la cuenta del bróker no se suma si ya contiene las posiciones;
5. ahorro ordinario no se suma;
6. deudas se restan si existen;
7. si una divisa no tiene FX, se presenta `NO VALORADO`, no 0.

Fórmula:

`patrimonio EUR(t) = caja EUR(t) + depósitos activos EUR(t) + posiciones valoradas EUR(t) + otros activos EUR(t) - deudas EUR(t)`

No hay tablas de deudas, `portfolio_valuations` ni `financials_summaries` en la BD real (`SQL-R6`).

## 5. Tres opciones

### A. Mínima, sin tablas nuevas

| Aspecto | Propuesta |
|---|---|
| Esquema | Ningún cambio. Reusar `ignore_in_analysis`, `account_balance_logs` y `savings.is_term_deposit`. |
| Traspasos | Detectar y marcar dos filas; sin identificador persistido, el vínculo es heurístico. |
| Saldo | Un saldo inicial/ajuste + suma de `incomes - expenses` y operaciones conocidas. |
| Trade Republic sin CSV | El usuario crea manualmente una entrada en TR o ajusta el saldo. |
| Importación | Señalar candidatos y permitir marcar ambas filas en una revisión. |
| Manual | 2 acciones para traspasos; 2-3 para compra/venta. |
| Esfuerzo | S |
| Riesgo | Medio/alto: pares pueden romperse, reimportarse o quedar con una sola pata. |
| Ganancia | Rápida, sin migración, pero no cumple bien la trazabilidad ni 1 clic. |

### B. Intermedia, recomendada

| Aspecto | Propuesta |
|---|---|
| Esquema | Añadir un `linked_operation_id` opcional a movimientos y logs existentes; no hace falta un ledger nuevo. Reusar `account_balance_logs` para saldo declarado del extracto. |
| Traspasos | Dos filas comparten el enlace. Una importación de ING puede crear una contraparte TR con estado confirmado/pendiente. |
| Inversión | BUY/SELL/DIVIDEND/FEE comparten enlace con el efecto de caja del bróker cuando procede. |
| Saldo | Derivado desde una ancla conciliada; los movimientos TR se pueden calcular aunque no haya importación de gastos/ingresos TR. |
| Importación | Heurística sugiere; el usuario confirma origen/destino en un clic. La reimportación enlaza por referencia externa/hash y no duplica. |
| Ahorro | Ordinario = objetivo, no patrimonio. Depósito = activo. |
| Manual | 0-1 al importar; 1-2 en operaciones manuales. |
| Esfuerzo | M |
| Riesgo | Medio/bajo si el backfill es reversible y se mantienen las filas actuales. |
| Ganancia | Cumple traspasos, saldo TR, gráficas y patrimonio sin reescribir módulos. |

El enlace debe permitir agrupar al menos:

- salida ING + entrada TR;
- compra + efecto de caja del bróker;
- venta + efecto de caja del bróker;
- dividendo/interés + entrada de caja;
- comisión + salida de caja;
- apertura/vencimiento de depósito + efecto de caja.

### C. Completa

| Aspecto | Propuesta |
|---|---|
| Esquema | Nueva tabla unificada de movimientos financieros y, a partir de ella, proyecciones de gasto, ingreso, caja, posición y depósito. |
| Importación | Un pipeline único para bancos y brokers, con referencias externas y conciliación. |
| Manual | Idealmente 0-1. |
| Esfuerzo | L |
| Riesgo | Alto: migración de 626 movimientos, lógica nueva en frontend/backend y posible ruptura de contratos. |
| Ganancia | Modelo más puro y extensible; no aporta suficiente valor inmediato frente a B. |

No se recomienda C ahora. Contradice la regla incremental y duplica una parte importante del modelo que ya funciona.

## 6. Recomendación única y orden de implementación

### 6.1 Recomendación

Adoptar **B: enlaces ligeros sobre las tablas existentes**, con estas reglas:

1. `saldo cuenta = ancla conciliada + movimientos`;
2. un traspaso son dos movimientos enlazados y excluidos de ingresos/gastos;
3. el efectivo del bróker es una cuenta de caja;
4. BUY/SELL mueven caja ↔ posición, nunca gasto ↔ ingreso ordinario;
5. depósito mueve caja ↔ depósito;
6. ahorro ordinario es objetivo/etiqueta;
7. patrimonio suma cada activo una vez.

### 6.2 Qué verá el usuario

#### Tabla de cuentas

| Cuenta | Caja calculada | Posiciones | Depósitos | Total de esa cuenta |
|---|---:|---:|---:|---:|
| ING | saldo de movimientos | 0 | 0/principal fuera si corresponde | caja + depósito asociado |
| Trade Republic caja | saldo efectivo TR | 0 | 0 | caja |
| Trade Republic posiciones | no se repite como caja | valor de mercado | 0 | posiciones |
| Cuenta ahorro | saldo calculado | 0 | 0 | caja |

#### Gráfica de ingresos/gastos

Incluye nóminas, compras, recibos y otros flujos reales según categoría.

Excluye:

- traspasos entre cuentas propias;
- compras y ventas de inversión;
- apertura/vencimiento de depósitos como ingreso/gasto;
- aportaciones/retiros que solo cambian la forma del patrimonio.

#### Gráfica de patrimonio

Incluye:

- efectivo;
- depósitos;
- inversiones;
- otros activos;
- deudas negativas.

Un traspaso o compra no cambia el total, salvo comisión, precio de mercado o impuesto/interés real.

### 6.3 Orden en pasos pequeños

1. **Definir saldo inicial por cuenta**
   - una fecha y saldo real por cuenta;
   - especialmente caja de Trade Republic.
2. **Clasificar cuentas**
   - cuenta de caja;
   - cuenta con caja de bróker;
   - contenedor de posiciones;
   - cuenta ahorro;
   - deuda.
3. **Calcular saldos sin cambiar datos**
   - mostrar saldo derivado y diferencia;
   - no sustituir automáticamente el saldo declarado.
4. **Añadir enlace ligero de operación**
   - traspasos, compras, ventas, dividendos y depósitos.
5. **Importación con sugerencia de traspaso**
   - importe opuesto ±3 días;
   - cuentas propias;
   - concepto/firma;
   - confirmación de origen/destino.
6. **Crear contraparte Trade Republic**
   - si solo existe la salida de ING, una confirmación crea la entrada TR;
   - si llega después el archivo TR, se enlaza.
7. **Caja del bróker desde inversión**
   - BUY/FEE descuentan;
   - SELL/DIVIDEND acreditan.
8. **Reinterpretar ahorro**
   - ordinario = objetivo;
   - depósito = activo.
9. **Exponer tabla/gráfica de patrimonio**
   - solo componentes con fuente y fecha;
   - `NO VALORADO` donde falten cotización/FX.
10. **Cerrar conciliación a 0,01 €**
    - aceptar el saldo o registrar una causa explícita.

### 6.4 Cumplimiento de criterios

| Criterio | Cómo se cumple |
|---|---|
| Saldo con tolerancia 0,01 € | Por ancla + movimientos + conciliación visible; cualquier diferencia bloquea “conciliado” |
| 6 escenarios con ≤2 acciones | 0-1 desde importación, 1-2 manual; detalle en sección 3 |
| Traspaso fuera de ingreso/gasto | ambas patas excluidas mediante el enlace y `ignore_in_analysis` |
| Patrimonio con cero doble conteo | una inclusión por activo: caja o posición, depósito activo una vez, ahorro ordinario cero veces |

## 7. Plan de migración reversible de datos existentes

1. **Inventario de lectura, sin modificar**
   - exportar/marcar el mapeo de 19 cuentas, 626 movimientos, 5 ahorros y 18 posiciones activas (20 filas totales).
   - no borrar ni fusionar filas.
2. **Clasificar las 19 cuentas**
   - decidir qué `accounts.balance` representa caja y cuáles no;
   - las 7 cuentas con posiciones requieren confirmación específica.
3. **Registrar ancla por cuenta**
   - fecha/saldo de extracto fiable;
   - si no existe, quedar `NO CONCILIADO`.
4. **Marcar ahorro ordinario como objetivo**
   - conservar sus 3 filas y 27.218,68 €;
   - excluirlos del total patrimonial hasta que el usuario confirme su papel.
5. **Mantener depósitos**
   - conservar principal, estado, vencimiento e intereses;
   - verificar que su principal ya no está en caja (`SQL-R2`).
6. **Proponer 7 traspasos históricos**
   - mostrar uno a uno;
   - no autoeditar;
   - al confirmar, enlazar o crear la contraparte faltante.
7. **No autoenlazar los 3 candidatos por importe**
   - requieren decisión humana por incompatibilidad semántica.
8. **Configurar Trade Republic**
   - añadir origen/perfil compatible con el CSV/Excel real en una fase posterior;
   - permitir importar saldo/caja aunque no haya gastos/ingresos.
9. **Recalcular en modo sombra**
   - mostrar saldo derivado, saldo declarado y diferencia;
   - dejar el saldo antiguo intacto durante validación.
10. **Activar nuevas pantallas por fases**
    - primero cuentas;
    - después traspasos;
    - después bróker/inversiones;
    - finalmente patrimonio.
11. **Rollback lógico**
    - no hacer `DELETE`;
    - desactivar enlaces o volver a la lectura anterior;
    - conservar `ignore_in_analysis` previo;
    - usar soft-delete/estado y mantener historial.

## 8. Preguntas abiertas

| # | Pregunta | Respuesta por defecto recomendada |
|---|---|---|
| 1 | ¿Trade Republic caja debe verse como cuenta separada de sus posiciones? | Sí. Una fila de caja y una sección de posiciones, aunque compartan banco. |
| 2 | ¿Una hucha propia es otra cuenta? | Sí, si tiene IBAN/producto separado. Si es una etiqueta dentro de ING, es objetivo, no cuenta ni activo adicional. |
| 3 | ¿Qué se hace con una salida a Trade Republic sin contraparte importada? | Crear una entrada pendiente en caja TR y pedir confirmación en un clic. |
| 4 | ¿Los ahorros ordinarios actuales se cuentan como patrimonio? | No por defecto. Se conservan como objetivos/saldos etiquetados y se revisan antes de sumar. |
| 5 | ¿Dividendos e intereses se muestran como ingresos mensuales? | Sí, en una categoría “rendimiento de inversión”, pero vinculados a caja y posición/log. |
| 6 | ¿Cómo tratar un reintegro en efectivo? | Excluir de gasto solo si existe una cuenta/cartera de efectivo que reciba la entrada. |
| 7 | ¿Qué saldo usar para iniciar una cuenta sin histórico completo? | El último saldo de extracto fiable; todo anterior queda `NO CONCILIADO`, no inventado. |

## 9. Conflictos con las decisiones fijas

1. **FIFO:** la decisión fijada exige FIFO, pero el cálculo actual reduce coste mediante precio medio ponderado (`api/services/investments/position_calculator.py:293`, `api/services/investments/position_calculator.py:370`). No se rediseña aquí; se limita a declarar el conflicto.
2. **Dividendos/comisiones/interés:** el código contempla esas acciones (`api/models/core/enums.py:44`), pero el enum `actionenum` de PostgreSQL solo contiene seis valores (`SQL-R6`). Debe resolverse antes de prometer el escenario d/e como funcional.
3. **Eulerpool/Yahoo:** la prioridad actual del código ya coincide con la decisión: Eulerpool primero, Yahoo después (`api/services/investments/market_quote_service.py:73`).
4. **Base EUR y FX:** la tabla `fx_rates` existe, pero contiene 0 filas (`SQL-R6`). Los activos no EUR no pueden valorarse en EUR hoy.
5. **CSV Trade Republic:** el UI acepta actualmente `.xls,.xlsx`, no `.csv` (`client/src/app/features/import/excel/excel-import.component.html:107`), y la BD no tiene perfil Trade Republic (`SQL-R5`). El flujo descrito asume una futura ampliación incremental, sin cambiar el formato parser existente.
6. **`portfolio_valuations`:** no existe en la BD y no se propone crearlo ahora (`SQL-R6`), respetando la decisión fijada.

## 10. Evidencia SQL reproducible

Las consultas se ejecutaron en una transacción `BEGIN READ ONLY` sobre PostgreSQL. Se omiten campos identificativos.

### SQL-R1. Conteos

```sql
SELECT 'accounts', count(*) FROM accounts WHERE deleted_at IS NULL
UNION ALL
SELECT 'expenses', count(*) FROM expenses WHERE deleted_at IS NULL
UNION ALL
SELECT 'incomes', count(*) FROM incomes WHERE deleted_at IS NULL
UNION ALL
SELECT 'savings', count(*) FROM savings WHERE deleted_at IS NULL
UNION ALL
SELECT 'savings_logs', count(*) FROM savings_logs WHERE deleted_at IS NULL
UNION ALL
SELECT 'investments', count(*) FROM investments WHERE deleted_at IS NULL
UNION ALL
SELECT 'investment_instruments', count(*) FROM investment_instruments WHERE deleted_at IS NULL
UNION ALL
SELECT 'investments_logs', count(*) FROM investments_logs WHERE deleted_at IS NULL;
```

Resultado: 19, 533, 93, 5, 0, 18, 30 y 39 respectivamente. Hay 20 filas totales en `investments`, 2 de ellas borradas. Una consulta separada confirmó 0 movimientos con `ignore_in_analysis=true`.

### SQL-R2. Saldos, ahorro y depósitos

Se consultaron:

- `accounts.id/name/currency/balance`;
- conteos por cuenta de `expenses`, `incomes`, `investments` y `savings`;
- `savings.is_term_deposit`, `amount`, `maturity_amount`, `net_interest`;
- `account_balance_logs.date/source/balance_before/amount/balance_after/reference_id`.

Resultado relevante:

- 3 ahorros ordinarios: 27.218,68 €;
- 2 depósitos activos: 17.610,69 € de principal y 17.706,98 € de vencimiento;
- 22 logs de saldo: 19 `opening_balance`, 1 `manual_adjustment`, 2 `term_deposit_open`;
- 7 cuentas EUR con posiciones: 47.445,24 € de saldo almacenado.

### SQL-R3. Conciliación de saldo

```sql
WITH opening AS (
  SELECT DISTINCT ON (account_id)
    account_id, date AS opening_date, balance_after AS opening_balance
  FROM account_balance_logs
  WHERE deleted_at IS NULL AND source = 'opening_balance'
  ORDER BY account_id, date, id
),
flows AS (
  SELECT account_id, date, amount FROM incomes WHERE deleted_at IS NULL
  UNION ALL
  SELECT account_id, date, -amount FROM expenses WHERE deleted_at IS NULL
)
SELECT
  a.id,
  a.balance AS declared,
  o.opening_balance,
  sum(f.amount) FILTER (WHERE f.date >= o.opening_date) AS net_flow,
  o.opening_balance
    + coalesce(sum(f.amount) FILTER (WHERE f.date >= o.opening_date), 0)
    AS derived
FROM accounts a
JOIN opening o ON o.account_id = a.id
LEFT JOIN flows f ON f.account_id = a.id
GROUP BY a.id, a.balance, o.opening_balance, o.opening_date;
```

Resultado de las tres cuentas con movimientos posteriores: ING Común -17.485,08 €, ING Silvia +5.010,98 € e ING Miguel +13.613,52 € de diferencia.

### SQL-R4. Heurística de traspasos

```sql
SELECT e.id, e.date, e.amount, e.description, i.id, i.date, i.description
FROM expenses e
JOIN incomes i
  ON i.account_id <> e.account_id
 AND i.amount = e.amount
 AND abs(e.date - i.date) <= 3
WHERE e.deleted_at IS NULL
  AND i.deleted_at IS NULL;
```

Resultado: 3 pares, ninguno confirmable por semántica. Una segunda consulta filtró `Movimiento ING`/titular propio y devolvió 7 gastos por 6.478,61 € sin contraparte. Una búsqueda amplia de `transferencia|traspaso|Trade Republic|MyInvestor|Naranja` devolvió 56 filas; 10 reintegros en efectivo sumaron 2.170,00 €.

### SQL-R5. Importación

Se consultaron `import_origins`, `import_profiles`, `accounts.import_origin_id` y `accounts.import_profile_id`.

Resultado:

- orígenes: ING Direct Bank y Carrefour Bank;
- perfiles: ING Excel Account y Carrefour Pass;
- perfil Trade Republic: ausente;
- columna `balance` en perfil ING: ausente;
- cuenta Trade Republic Miguel asociada al perfil ING, sin movimientos importados en `expenses`/`incomes`.

### SQL-R6. Inversiones, enum y FX

```sql
SELECT enumlabel
FROM pg_enum e
JOIN pg_type t ON t.oid = e.enumtypid
WHERE t.typname = 'actionenum'
ORDER BY e.enumsortorder;
```

Resultado: BUY, SELL, TRANSFER, DEPOSIT, WITHDRAW y HOLD.

Otros resultados:

- 0 filas `fx_rates`;
- 6/30 patas con precio/moneda compatibles, valor 38.834,75 €;
- 24 patas no valoradas por mercado;
- 0 tablas `financials_summaries`, `portfolio_valuations`, `debts`, `loans` o `account_transfers`;
- cuenta BTC 0,30168392 frente a 0,29994643 unidades calculadas en la posición.

### SQL-R7. Esquema real

Se obtuvo mediante `information_schema.columns` para cuentas, movimientos, ahorro, inversión, importación y conciliación. Diferencias relevantes frente a `docs/003-database/er.sql`:

- `accounts.currency` existe en BD/ORM, pero no en su bloque del documento (`api/models/finance/account_model.py:15`);
- `savings.user_id` aparece en `er.sql`, pero no en la BD ni en el ORM;
- `incomes.user_id` aparece en `er.sql`, pero no en la BD ni en el ORM;
- `import_origins`/`import_profiles` reales usan `code`, `origin_id`, `header_row_guess`, `columns`, `file_type` y `version`;
- el documento usa algunas columnas antiguas de `investments` que no existen como tal en el ORM actual.

## Cierre: archivos revisados

### Archivos

- `docs/003-database/er.sql`
- `docs/er-inversiones.md`
- `api/models/finance/account_model.py`
- `api/models/finance/account_balance_log_model.py`
- `api/models/expenses/expense_model.py`
- `api/models/incomes/income_model.py`
- `api/models/savings/saving_model.py`
- `api/models/savings/saving_log_model.py`
- `api/models/investments/investment_model.py`
- `api/models/investments/investment_log_model.py`
- `api/models/investments/fx_rate_model.py`
- `api/models/core/enums.py`
- `api/services/finance/account_service.py`
- `api/services/finance/account_balance_service.py`
- `api/services/savings/saving_service.py`
- `api/services/savings/saving_log_service.py`
- `api/services/imports/import_service.py`
- `api/services/investments/investment_log_service.py`
- `api/services/investments/position_calculator.py`
- `api/services/investments/position_service.py`
- `api/services/investments/market_quote_service.py`
- `api/repositories/summaries/summary_repository.py`
- `api/schemas/finance/account_schema.py`
- `api/schemas/imports/import_schema.py`
- `api/schemas/savings/saving_schema.py`
- `api/schemas/investments/investment_log_schema.py`
- `api/alembic/versions/c202612040001_term_deposits.py`
- `api/alembic/versions/c202612040002_account_balance_history.py`
- `api/alembic/versions/c202611300004_opening_balance_reference.py`
- `client/src/app/features/import/excel/excel-import.component.ts`
- `client/src/app/features/import/excel/excel-import.component.html`
- `client/src/app/features/import/preview/import-preview/import-preview.component.ts`
- `client/src/app/features/import/preview/import-preview/import-preview.component.html`
- `client/src/app/services/import/excel-parser.service.ts`
- `client/src/app/features/banks/banks-accounts/banks-accounts.component.ts`
- `client/src/app/features/savings/savings.component.ts`
- `client/src/app/features/savings/savings-log/savings-log/savings-log.component.ts`
- `client/src/app/features/investments/investments-log/investments-log.component.ts`

### Tablas PostgreSQL

- `accounts`, `account_users`, `account_balance_logs`
- `expenses`, `incomes`, `expenses_categories`, `incomes_categories`, `sources`
- `savings`, `savings_logs`
- `investments`, `investments_categories`, `investment_instruments`, `investments_logs`
- `instruments`, `market_quotes`, `fx_rates`
- `managed_portfolio_openings`, `managed_portfolio_fund_entries`
- `import_origins`, `import_profiles`
- `alembic_version`
- Catálogos: `information_schema.columns`, `information_schema.tables`, `pg_enum`, `pg_type`
