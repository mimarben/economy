# `app-data-table` — Guía de migración

Componente tabla reutilizable sobre Angular Material (`mat-table`) para
sustituir progresivamente a `app-generic-table`.

Señales, `OnPush`, tipado estricto. Sin dependencias adicionales.

---

## 1. Columnas tipadas (`DataTableColumn<T>`)

Cada columna se declara con el tipo de datos que contiene:

```ts
import { DataTableColumn } from '@shared/data-table/data-table.types';

const columns: DataTableColumn<Expense>[] = [
  { field: 'name',       header: 'fields.name',      type: 'text' },
  { field: 'date',       header: 'fields.date',      type: 'date' },
  { field: 'amount',     header: 'fields.amount',    type: 'amount', tone: 'negative', currencyField: 'currency' },
  { field: 'category_id', header: 'fields.category', type: 'category' },
];
```

### Campos comunes

| Campo          | Oblig. | Descripción |
|----------------|--------|-------------|
| `field`        | Sí     | Clave del modelo |
| `header`       | Sí     | Clave i18n |
| `type`         | Sí     | `text` / `date` / `amount` / `percentage` / `category` |
| `sortable`     | No     | `true` por defecto; `false` para deshabilitar |
| `filterable`   | No     | `true` por defecto; `false` para ocultar filtros |
| `minWidth`     | No     | Ancho mínimo CSS (ej. `'10rem'`) |
| `align`        | No     | `'left'` / `'right'` / `'center'` (por defecto según `type`) |
| `footer`       | No     | `'sum'` para total en footer; `'none'` para ocultar |
| `formatter`    | No     | `(value: unknown, row: T) => string` — convierte valor a texto |
| `filterOptions`| No     | `DataTableFilterOption[]` para `type: 'category'` |
| `currency`     | No     | Divisa fija (ej. `'EUR'`) |
| `currencyField`| No     | Campo del modelo que contiene la divisa |
| `tone`         | No     | `'positive'`, `'negative'` o `'neutral'` para colorear importes |

---

## 2. Inputs del componente

| Input               | Tipo                     | Default          | Descripción |
|---------------------|--------------------------|------------------|-------------|
| `data`              | `readonly T[]`           | **requerido**    | Filas a mostrar |
| `columns`           | `readonly DataTableColumn<T>[]` | **requerido** | Configuración de columnas |
| `loading`           | `boolean`                | `false`          | Estado de carga |
| `pageSize`          | `number`                 | `10`             | Filas por página |
| `defaultSort`       | `DataTableSort \| null`  | `null`           | Orden inicial |
| `maxHeight`         | `string`                 | `'65vh'`         | Altura máxima del scroll |
| `title`             | `string` (clave i18n)    | `''`             | Título de la tarjeta |
| `subtitle`          | `string` (clave i18n)    | `''`             | Subtítulo |
| `emptyMessage`      | `string` (clave i18n)    | `'table.no_data'`| Sin datos |
| `noResultsMessage`  | `string` (clave i18n)    | `'table.no_results'`| Filtros sin resultados |
| `errorMessage`      | `string` (clave i18n)    | `''`             | Mensaje de error |
| `selectable`        | `boolean`                | `false`          | Filas seleccionables |
| `showEdit`          | `boolean`                | `true`           | Botón editar |
| `showDelete`        | `boolean`                | `true`           | Botón eliminar |
| `confirmDelete`     | `boolean`                | `true`           | Confirmación antes de eliminar |
| `showSearch`        | `boolean`                | `true`           | Buscador global |
| `showFilters`       | `boolean`                | `true`           | Panel de filtros |
| `showExport`        | `boolean`                | `true`           | Botón CSV |
| `showAdd`           | `boolean`                | `false`          | Botón añadir |
| `addLabel`          | `string` (clave i18n)    | `'common.add'`   | Texto del botón añadir |
| `exportFilename`    | `string`                 | `''`             | Nombre base del CSV |

---

## 3. Outputs

| Output       | Tipo         | Se emite cuando… |
|-------------|-------------|------------------|
| `edit`      | `T`         | Se pulsa editar |
| `delete`    | `T`         | Se confirma la eliminación (o directamente si `confirmDelete=false`) |
| `rowSelect` | `T`         | Se hace clic en una fila (solo si `selectable=true`) |
| `add`       | `void`      | Se pulsa «Añadir» (solo si `showAdd=true`) |

---

## 4. Plantillas por columna

Para sobrescribir la representación de una columna, define un
`ng-template` con la directiva `appDataTableCell`:

```html
<app-data-table [data]="expenses" [columns]="columns" …>
  <ng-template appDataTableCell="amount" let-row="row" let-value="value">
    <strong>{{ value | currency: row.currency : 'symbol' : '1.2-2' }}</strong>
  </ng-template>
</app-data-table>
```

El contexto expone: `$implicit` (row), `row`, `value`, `column`.

---

## 5. Filtros

Los filtros se activan con `showFilters=true` (por defecto). Aparecen en un
panel colapsable. Por tipo de columna:

| Tipo         | Filtro |
|-------------|--------|
| `text`      | Texto libre |
| `date`      | Rango de fechas (`mat-date-range-input`) |
| `amount`/`percentage` | Mín./Máx. numéricos |
| `category`  | Multi-select si tiene `filterOptions`; texto libre si no |

El buscador global (`showSearch=true`) busca en todas las columnas.

Los filtros se combinan con el buscador (intersección). Cada columna
se puede filtrar individualmente.

---

## 6. CSV

Se genera con:
- BOM (`\uFEFF`)
- Separador `;`
- Comillas dobles en todos los campos
- `es-ES` para fechas (`dd/MM/yyyy`) y números (coma decimal)
- Orden y filtros activos respetados
- Traducción de valores (categorías, booleanos)

---

## 7. Totales en footer

- Columnas de tipo `amount` o con `footer: 'sum'` muestran suma.
- Si hay múltiples divisas, se muestra «—» con tooltip explicativo.
- La primera columna no sumable muestra la etiqueta «Total».

---

## 8. Migración desde `app-generic-table`

### Paso 1: Añadir el import

```ts
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
```

### Paso 2: Convertir la definición de columnas

De:

```ts
columns: TableColumn[] = [
  { key: 'name', label: 'Name', sortable: true },
];
```

A:

```ts
readonly columns = signal<DataTableColumn<MyModel>[]>([]);
// o en un método:
this.columns.set([
  { field: 'name', header: 'fields.name', type: 'text' },
]);
```

### Paso 3: Reemplazar el template

De:

```html
<app-generic-table [data]="data" [columns]="columns" …>
```

A:

```html
<app-data-table [data]="data()" [columns]="columns()" …>
```

### Paso 4: Ajustar eventos

| Generic | Data Table |
|---------|------------|
| `(edit)` | `(edit)` |
| `(add)`  | `(add)`   |
| Eliminar: on Delete button click en generic → en data-table el delete se emite **después de confirmar** el diálogo. |

### Paso 5: Añadir señales

`app-data-table` espera señales (o valores planos); usa `()` para acceder.

```html
<app-data-table
  [data]="mySignal()"
  [columns]="columnsSignal()"
  [loading]="isLoading()"
  [errorMessage]="errorMessage()"
  …
>
```

---

## 9. i18n requerida

Añade al menos estas claves en `es.json` / `en.json`:

```json
{
  "table": {
    "no_data": "No hay registros.",
    "no_results": "Ningún registro coincide con los filtros.",
    "caption": "Tabla de datos",
    "region_label": "Tabla de datos desplazable",
    "filters": "Filtros",
    "filters_hint": "Los filtros se combinan con el buscador.",
    "clear_filters": "Limpiar filtros",
    "clear_search": "Limpiar búsqueda",
    "export_csv": "Exportar CSV",
    "export_default": "datos",
    "results": "{{filtered}} de {{total}} registros",
    "records": "{{total}} registros",
    "total": "Total",
    "mixed_currency": "No se pueden sumar importes en distintas divisas.",
    "confirm_delete_title": "Eliminar registro",
    "confirm_delete_message": "¿Seguro que quieres eliminar este registro? Esta acción no se puede deshacer.",
    "from": "Desde",
    "to": "Hasta",
    "min": "Mín.",
    "max": "Máx."
  }
}
```

---

## 10. Tests

```bash
cd client
CHROME_BIN=/usr/bin/google-chrome-stable npx ng test \
  --watch=false \
  --browsers=ChromeHeadless \
  --builder-mode=application \
  --include=src/app/shared/components/data-table/data-table.component.spec.ts
```

---

## 11. Notas técnicas

- La tabla usa `changeDetection: ChangeDetectionStrategy.OnPush`.
- `data`, `columns` y demás inputs son señales (`input()` de Angular 21).
- Espacio de nombres `@shared/data-table/` resuelve a
  `client/src/app/shared/components/data-table/`.
- El sticky de columnas usa `position: sticky` nativo de CDK.
- El scroll vive en `.table-scroll`, **no** en la tabla (el tema global pone
  `overflow: hidden` en `.mat-mdc-table`).
- `filterPredicate` personalizado para búsqueda global + filtros por columna.
- El CSV se descarga sin librerías externas (`Blob` + `URL.createObjectURL`).