# Dominio de inversiones: auditoría y modelo objetivo

## Problemas detectados

- La composición anterior (`instrument_compositions`) vinculaba dos instrumentos y no la inversión real de la cartera. Esto permitía confundir exposición analítica con patrimonio comprado.
- El dashboard agrupaba posiciones por ISIN. Dos inversiones distintas del mismo activo se presentaban como una sola posición y las inversiones sin ISIN quedaban en una lista separada.
- `investments.isin` duplicaba el identificador del instrumento. Se conserva temporalmente por compatibilidad, pero `investments.instrument_id` y `instruments.isin` pasan a ser la relación canónica.
- Los servicios y routers todavía importaban la tabla/servicio de composición antigua después de que la migración los había retirado.
- Los contratos Pydantic, TypeScript y Angular del dashboard no coincidían: la UI esperaba campos de agrupación por ISIN mientras el DTO nuevo representaba una inversión.
- La caché de mercado creaba instrumentos con una categoría hardcodeada. Esto mezclaba proveedor, identidad patrimonial y clasificación.
- La integración Eulerpool probaba endpoints de forma genérica para todo activo. La documentación oficial distingue ETF, acciones/cripto, perfiles de fondos y búsqueda de bonos; los bonos no tienen un endpoint de precio documentado y quedan como no disponibles.

## Modelo objetivo

1. `investments` es una posición/producto real del usuario y mantiene categoría, cuenta, divisa, importe, instrumento principal opcional y sus logs de valoración.
2. `instruments` representa exclusivamente el activo de mercado. Puede no pertenecer a una categoría del usuario y puede no tener ISIN. El ISIN es una columna más del instrumento (`instruments.isin`), único entre instrumentos activos.
3. Las inversiones se relacionan con sus componentes mediante `investment_compositions` (varios a varios con peso). Las piezas de una cartera (por ejemplo, un fondo Amundi) son `instruments` aunque el usuario no los haya comprado por separado; así un mismo fondo puede aparecer en varias carteras con pesos distintos y solo las inversiones suman patrimonio. No hay tabla intermedia de identificadores: `instrument_identifiers` se eliminó en `c202611260001`. Si en el futuro hacen falta tickers, se añade una columna `ticker` a `instruments`.
4. `investment_compositions` relaciona inversión real → instrumento componente con peso, nota, vigencia inicial y final. Las nuevas versiones cierran la anterior; una corrección realizada el mismo día actualiza la versión vigente.
5. `investments_logs` conserva la valoración histórica de la posición, con origen manual/proveedor y sin mezclarla con cotizaciones.
6. `market_quote_history` guarda precios del instrumento, proveedor, moneda y fecha de mercado. `market_quotes` es sólo caché de la cotización actual.

Las composiciones anidadas no se materializan: cada componente sigue siendo un instrumento. Esto cubre carteras y fondos sin introducir ciclos ni crear nuevas posiciones patrimoniales.

## Eulerpool

Implementación basada en la referencia oficial:

- Búsqueda: `/api/1/equity/search`.
- ETF: `/api/1/etf/quotes/{identifier}` y `/api/1/etf/profile/{identifier}`.
- Acciones: `/api/1/equity/quotes/{identifier}` y `/api/1/equity/profile/{identifier}`.
- Criptomonedas: `/api/1/crypto/quotes/{identifier}` y `/api/1/crypto/profile/{identifier}`.
- Fondos: `/api/1/mutual-fund/profile/{identifier}` para NAV; no se afirma que exista una serie histórica documentada.
- Bonos: se confirma búsqueda/listado y curvas de rendimiento, pero no un precio genérico por ISIN. Se devuelven como no disponibles para no fabricar cotizaciones.

La autenticación, URL base, timeout, throttling, caché, historial y normalización quedan centralizados en el proveedor/servicio backend.

## Migración

`c202611210001` conserva las tablas históricas:

- `instrument_compositions` se renombra a `instrument_compositions_legacy`.
- Las composiciones activas vinculadas a una inversión activa se copian al nuevo modelo; la fecha inicial es la fecha de creación de la composición antigua. Las filas no vinculadas permanecen en la tabla de legado.
- Si una tabla `investment_compositions` compatible ya fue creada por `create_all`, se conserva; la migración se detiene si su esquema es incompatible o si un peso antiguo no puede representarse sin pérdida.
- Las aportaciones antiguas que se consolidan quedan como `investments_logs` y las filas fuente se eliminan lógicamente, no físicamente.
- Los logs previamente asociados a una aportación consolidada se reasignan a la inversión producto.
- No se eliminan históricos de valoración; la migración elimina puntos de cotización duplicados antes de crear el índice de unicidad.
- Los identificadores ambiguos por normalización se desactivan con `deleted_at`; no se borran.

La migración se debe ejecutar tras copia de seguridad. Requiere conexión a la base de datos para comprobar el esquema existente y validar los pesos:

```bash
cd api
.venv/bin/alembic upgrade c202611210001
```

## ISIN en instruments (c202611260001)

- `instruments` gana la columna `isin`; se copia el ISIN principal de cada fila de `instrument_identifiers` y la tabla se elimina.
- La migración se detiene sin borrar nada si existen identificadores activos que no sean ISIN o si dos instrumentos activos comparten ISIN.
- El índice único parcial `uq_instruments_isin_active` impide dos instrumentos activos con el mismo ISIN.
- Se retiran el router, el servicio y la pantalla de identificadores, así como la búsqueda de instrumentos por ticker o identificador de proveedor.

```bash
cd api
.venv/bin/alembic upgrade head
```

## Escenarios cubiertos

- Fondo Naranja 75/25 ING: 13 componentes, peso total 100 %, componentes permitidos sin identificador.
- Cartera Red MyInvestor: inversión principal sin ISIN, siete instrumentos con ISIN y peso total 100 %; sólo una posición en `investments`.
