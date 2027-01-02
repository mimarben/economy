/**
 * Tipos públicos de `app-data-table`.
 *
 * `field` está restringido a las claves reales de T para que un cambio en el
 * modelo rompa la compilación en vez de dejar una columna vacía en runtime.
 */
export type DataTableColumnType = 'text' | 'date' | 'amount' | 'category' | 'percentage';

export type DataTableAlign = 'left' | 'center' | 'right';

export type DataTableTone = 'auto' | 'positive' | 'negative' | 'neutral';

export type DataTableFooter = 'sum' | 'none';

export type DataTableFilterPrimitive = string | number | boolean;

export interface DataTableFilterOption {
  value: DataTableFilterPrimitive;
  label: string;
}

export interface DataTableColumn<T> {
  /** Clave del modelo que se muestra en la celda. */
  field: Extract<keyof T, string>;
  /** Clave i18n; se traduce con el pipe `translate`. */
  header: string;
  type: DataTableColumnType;
  /** Por defecto `true`. */
  sortable?: boolean;
  /** Por defecto `true`. */
  filterable?: boolean;
  /** Ancho mínimo CSS, por ejemplo `'12rem'`. */
  minWidth?: string;
  /** Por defecto: derecha para importes/porcentajes, izquierda para el resto. */
  align?: DataTableAlign;
  /** Formatea el valor mostrado, el usado en el buscador y el exportado a CSV. */
  formatter?: (value: unknown, row: T) => string;
  /** Ajusta automáticamente la altura para contenido con varias líneas. */
  autoHeight?: boolean;
  /** Permite que el contenido de la celda se distribuya en varias líneas. */
  wrapText?: boolean;
  /** Opciones del selector múltiple cuando `type` es `category`. */
  filterOptions?: readonly DataTableFilterOption[];
  /** Divisa para columnas de importe. Por defecto `'EUR'`. */
  currency?: string;
  /** Decimales máximo de un importe. Por defecto `2`; los totales de fondos usan `3`. */
  decimals?: number;
  /** Campo de la fila del que leer la divisa (tablas multidivisa). */
  currencyField?: Extract<keyof T, string>;
  /** Color del importe: `negative` para gastos, `positive` para ingresos, `auto` por signo. */
  tone?: DataTableTone;
  /** Total en el footer. Por defecto `sum` para importes y `none` para el resto. */
  footer?: DataTableFooter;
}

export interface DataTableSort {
  active: string;
  direction: 'asc' | 'desc';
}

export interface DataTableTreeConfig<T> {
  getId: (row: T) => string | number;
  getChildren: (row: T) => readonly T[];
  rowFields?: (row: T) => Readonly<Record<string, unknown>>;
}

/** Estado interno de un filtro de columna. */
export interface DataTableFilterValue {
  text?: string;
  /** Valor tal cual se escribe en el input; se parsea al aplicar el filtro. */
  min?: string;
  max?: string;
  from?: Date | null;
  to?: Date | null;
  selected?: DataTableFilterPrimitive[];
}

export interface DataTableCellContext<T> {
  $implicit: T;
  row: T;
  value: unknown;
  column: DataTableColumn<T>;
}

export interface DataTableFooterTotal {
  total: number;
  mixed: boolean;
  currency: string;
}
