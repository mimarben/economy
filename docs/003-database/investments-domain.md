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

### Instrumentos y movimientos agrupados

En la tabla de instrumentos de una cartera, las unidades incluyen los movimientos
de los instrumentos correspondientes en sus posiciones hijas. No se copian ni
se modifican esos movimientos. El precio y el total mostrados usan la última
cotización guardada en la divisa de la inversión; si falta, se muestran como
no disponibles. El porcentaje solo se calcula cuando todas las posiciones con
unidades tienen una cotización compatible. La carga normal no consulta al
proveedor; utiliza la actualización de cotizaciones del panel.

El capital neto de una cartera suma compras y aportaciones y resta ventas y
retiradas, tanto de la cartera como de sus fondos. Por tanto, si una aportación
financia una compra interna, ambas se incluyen en ese indicador.

El formulario calcula el tercero de unidades, precio e importe en compras y
ventas, con las comisiones correspondientes. Las transferencias entre
instrumentos de la misma cartera, cuenta y divisa se registran como dos
movimientos vinculados en una transacción y trasladan el coste de adquisición.
Se indican por separado las unidades de origen y destino. La operación se
elimina completa y no se puede editar por partes. Para evitar modificar el
coste de una transferencia ya registrada, no se permiten cambios anteriores
que la alteren ni transferencias anteriores a otros movimientos de los fondos.
Las acciones antiguas se conservan en el histórico.

1. `investments` representa una posición en una cuenta. Su instrumento principal es opcional; las unidades y el dinero provienen de sus operaciones, no de la posición.
2. `instruments` identifica el producto: ISIN (único entre instrumentos activos), ticker, mercado y divisa de cotización. Una compra directa de un ETC se vincula a su instrumento; solo se necesita una composición al 100 % si se trata de un producto distinto que contiene ese ETC.
3. Las piezas de una cartera son instrumentos aunque no se hayan comprado por separado. Sus pesos representan exposición y no se suman al patrimonio. El esquema actual admite una plaza por instrumento; si se necesita negociar el mismo ISIN en varias plazas simultáneamente, conviene modelar los listings aparte y elegir uno por posición.
4. `investment_compositions` relaciona el instrumento principal con sus componentes, pesos y vigencia. Las posiciones del mismo instrumento comparten su composición. Para gestionarla desde una posición, primero hay que vincularle su instrumento principal; este no puede añadirse como componente de sí mismo.
5. `investments_logs` guarda compras, ventas, dividendos, intereses y otras operaciones. Dividendos e intereses son entradas de efectivo sin unidades; un registro `hold` es una valoración del banco y no cambia las unidades ni el precio medio de compra.
6. `market_quote_history` guarda precios del instrumento, proveedor, moneda y fecha de mercado. `market_quotes` es sólo caché de la cotización actual.

Las composiciones anidadas no se materializan: cada componente sigue siendo un instrumento. Esto cubre carteras y fondos sin introducir ciclos ni crear nuevas posiciones patrimoniales.

El catálogo permite editar instrumentos sin categoría. El borrado es lógico y solo se permite para instrumentos sin posiciones ni composiciones vinculadas (no borradas), para conservar el histórico y evitar que desaparezcan componentes de una cartera.

En el formulario del catálogo, el mercado y las divisas se eligen de las listas disponibles; los códigos antiguos ya guardados se conservan al editar. El mercado y la divisa de cotización son opcionales.

En **Inversiones**, añade uno por uno los instrumentos existentes del catálogo que quieras asignar a la misma posición. `POST /api/investments/{investment_id}/instruments` guarda la asignación y la devuelve (`201`) sin registrar ninguna compra. `GET` en la misma ruta lista las asignaciones; las unidades y el precio se registran mediante movimientos.

Al registrar compras o ventas, rellena dos de estos campos: unidades, precio unitario e importe. El formulario calcula el tercero; el importe suma las comisiones en ambos casos, inicialmente a cero. En ventas este importe no representa necesariamente el ingreso neto recibido: se usa tal cual en el capital neto y el cálculo de ganancia. Si el extracto indica un total distinto al calculado, puedes introducirlo manualmente; al cambiar después la comisión se recalcula a partir de unidades y precio. Los importes históricos guardados se conservan hasta que se editen. Las valoraciones (`hold`) no se calculan como compras.

Si solo aumenta el valor de la posición y no hay un abono separado, registra la nueva valoración con **Mantener** (`hold`): es una ganancia no realizada, no un dividendo. Registra un reparto de un fondo como **Dividendo** (`dividend`) y un cupón de bono abonado como interés como **Interés** (`interest`), con el importe cobrado, la fecha, la cuenta receptora y el producto correspondiente si la posición tiene instrumentos agrupados. Se suma a la rentabilidad de la inversión y al saldo de la cuenta, pero no añade unidades. Si el valor liquidativo cae en la misma cuantía que un reparto, esa caída por sí sola no es una pérdida adicional: el efectivo recibido forma parte del rendimiento total.

Para una cartera gestionada, usa **Aportación** (`deposit`) con la fecha y el importe ingresado, sin unidades ni precio. Guarda el saldo del banco por separado con **Mantener** (`hold`), poniendo el saldo en **Valor actual**. Si ya hay un saldo guardado del mismo día, corrígelo en lugar de duplicarlo. Para carteras que se siguen solo por saldo bancario (sin libro por ISIN), se puede registrar una única aportación por el capital histórico aportado en la fecha del saldo de partida, sin volver a registrar esas aportaciones por separado. En ese caso el panel calcula la ganancia y el porcentaje simple de la cartera, no una rentabilidad ponderada por fechas. Si el último saldo es anterior a un movimiento de dinero, el panel no los compara hasta registrar un saldo actualizado.

## Eulerpool

Implementación basada en la referencia oficial:

- Búsqueda: `/api/1/equity/search`.
- ETF: `/api/1/etf/quotes/{identifier}` y `/api/1/etf/profile/{identifier}`.
- Acciones: `/api/1/equity/quotes/{identifier}` y `/api/1/equity/profile/{identifier}`.
- Criptomonedas: `/api/1/crypto/quotes/{identifier}` y `/api/1/crypto/profile/{identifier}`.
- Fondos: `/api/1/mutual-fund/profile/{identifier}` para NAV; no se afirma que exista una serie histórica documentada.
- Bonos: se confirma búsqueda/listado y curvas de rendimiento, pero no un precio genérico por ISIN. Se devuelven como no disponibles para no fabricar cotizaciones.

La autenticación, URL base, timeout, throttling, caché, historial y normalización quedan centralizados en el proveedor/servicio backend.

Al actualizar cotizaciones, las acciones y ETF con ISIN y ticker solo usan el precio de la plaza elegida si se puede verificar el ISIN. Para un fondo identificado por ISIN, se busca primero su valor liquidativo en Yahoo Finance, sin exigir el ticker ni la plaza del catálogo; Eulerpool queda como alternativa. Cuando el fondo cotiza en otra divisa, la valoración puede usar el tipo de cambio publicado por Yahoo; el importe convertido no se registra como cierre oficial.

Para criptomonedas con un par explícito como `BTC-EUR`, se consulta ese par sin añadir el sufijo de una bolsa. También se admite el formato antiguo `BTC--EUR`.

El refresco del panel limita la espera de los proveedores a 40 segundos. Actualiza `market_quotes` con la primera cotización disponible para cada instrumento y conserva la anterior si no hay respuesta a tiempo. La fecha de consulta y la fecha de la cotización se guardan por separado.

El panel abre con las últimas cotizaciones guardadas y permite refrescarlas globalmente o por posición. Muestra el coste medio unitario ponderado de las unidades que quedan (sin comisiones), la última cotización y su fecha, el valor de mercado y el último valor bancario por separado. Los totales no mezclan divisas.

Al actualizar, también se consultan los componentes identificados de la composición. Para una cartera gestionada, el reparto por fondo es una estimación: último saldo bancario multiplicado por el peso registrado, sin normalizar pesos incompletos. No son unidades ni ganancias por fondo, y la cotización de cada componente no se usa para reconstruir el saldo de la cartera. Sin aportaciones registradas, el saldo bancario no se presenta como ganancia.

Como indicación separada del saldo bancario, la estimación de mercado multiplica cada asignación inicial por el cociente entre el último precio y el precio de partida del fondo. Se requiere una composición vigente en la fecha del saldo, pesos que sumen exactamente 100 %, precios de todos los componentes en la divisa de la posición en la fecha del saldo y una fecha posterior común. No se usa un total parcial ni se suma el estimado al patrimonio real. Una aportación posterior al saldo requiere una nueva valoración bancaria. Para fondos sin plaza, se conserva en `market_daily_closes` solo el NAV de Eulerpool verificado por ISIN con divisa y fecha explícitas (`navDate`), bajo la clave `NAV:<ISIN>`; la fecha de consulta no sustituye a la del NAV.

«Ver compras» muestra compras, última cotización y los cierres locales de los últimos 12 meses. El gráfico solo compara precios en la divisa de la posición. «Rellenar con Eulerpool» consulta ese intervalo, añade los cierres recibidos y no inventa puntos en días sin negociación. Abrir el diálogo no llama a Eulerpool. Un fallo de proveedor conserva la serie local.

`market_daily_closes` guarda un cierre de Eulerpool por día UTC, instrumento y plaza verificada (ISIN, ticker y mercado). Actualizar cotizaciones también guarda el cierre recibido; el script `refresh_market_quotes.py` permite programar esa misma actualización diaria. Los precios del histórico anterior no se copian porque no guardan la plaza. No se eliminan ni se cambian operaciones o cotizaciones existentes.

### Fondos registrados como posiciones de una cartera

Los fondos agrupados son posiciones ordinarias (`investments.parent_investment_id`) con sus propios movimientos en `investments_logs`. En **Registro de inversiones**, el selector muestra la cartera, el fondo y el ISIN. El dashboard muestra un total para la cartera y debajo los fondos con participaciones, coste medio, importe invertido y valor de mercado. Los fondos no se vuelven a sumar por separado ni se valoran mediante pesos.

Las migraciones `c202611300003` y `c202611300004` convierten las fotos iniciales completas sin efectivo ni otros movimientos: un saldo consolidado por fondo con las participaciones, coste medio e importe exacto, y una valoración separada con el NAV en su fecha original. La apertura consolidada no representa una lista de ejecuciones históricas. El importe invertido comunicado por el banco es la base de coste; la diferencia por redondeo del coste medio mostrado no es una comisión.

### Formato legado de carteras gestionadas

Una apertura (`managed_portfolio_openings`) fija la fecha de corte y la fecha del NAV de la foto. El efectivo de apertura es opcional: desconocido no significa cero. Las líneas `opening` guardan las participaciones y el NAV por ISIN; el coste histórico comunicado por el banco es informativo y no se usa para la ganancia desde la apertura.

El contrato anterior se conserva para aperturas con efectivo confirmado, con otros movimientos o con costes incompletos. Esas carteras no se convierten automáticamente, porque una foto no basta para reconstruirlas como posiciones agrupadas.

El panel no usa pesos fijos para valorar una cartera con apertura. Calcula el peso de cada fondo como su valor de mercado (participaciones × NAV) dividido por el valor de todos los fondos, sin efectivo. Para el total actualizado y los pesos exige un NAV fechado en la divisa de la cartera con una fecha común para los fondos con participaciones y no anterior a los movimientos que incluye. El historial de precio por ISIN muestra el NAV de apertura junto a los cierres verificados guardados en el último año, sin inventar precios ni confundirlos con las compras. El valor total con efectivo se omite si se desconoce el efectivo inicial; el P/L desde la foto no necesita ese dato porque ese saldo se cancela al restar la apertura. El saldo informado por el banco permanece separado y no se suma al valor del libro. La API permite dar de alta la apertura mediante `POST /positions/{id}/opening`.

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
.venv/bin/alembic upgrade c202611260001
```

**Si la base todavía no está en `c202611280002`, no habilitar el reinicio destructivo para avanzar:** esa revisión elimina filas de posiciones, operaciones e historial de cotizaciones y su `downgrade` no las recupera. Desde `c202611280002`, `c202611300001` solo añade la tabla de cierres.

Si el arranque en modo `create_all` ya creó `market_daily_closes`, comprueba sus columnas y restricciones antes de registrar la revisión en Alembic. Usa el modo `migrations` para que Alembic gestione el esquema.

## Escenarios cubiertos

- Fondo Naranja 75/25 ING: 13 componentes, peso total 100 %, componentes permitidos sin identificador.
- Cartera Red MyInvestor: inversión principal sin ISIN, siete instrumentos con ISIN y peso total 100 %; sólo una posición en `investments`.
