import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  DOCUMENT,
  TemplateRef,
  computed,
  contentChildren,
  effect,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import type { Type } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import {
  ColDef,
  ICellRendererParams,
  IRowNode,
  ValueGetterParams,
} from 'ag-grid-community';
import type { GetRowHeight, IsFullWidthRow } from 'ag-grid-community';

import { ConfirmDialogComponent, ConfirmDialogData } from '../confirm-dialog/confirm-dialog.component';
import { DataGridComponent, DataGridSumColumn } from '../data-grid/data-grid.component';
import { DataTableCellDirective } from './data-table-cell.directive';
import {
  DataTableActionsRendererComponent,
  DataTableCellRendererComponent,
  DataTableActionsRendererParams,
  DataTableCellRendererParams,
} from './data-table-cell-renderers';
import { compararEs } from '@app/utils/ordenar-es';
import {
  DataTableColumn,
  DataTableCellContext,
  DataTableFooterTotal,
  DataTableSort,
} from './data-table.types';

/**
 * Tabla CRUD reutilizable sobre AG Grid Community.
 *
 * Incluye orden, paginación, estados de carga/vacío, columnas fijas, filtros
 * por columna AG Grid, búsqueda rápida, totales sobre los datos filtrados y
 * exportación CSV. Las columnas y sus valores están tipados con `DataTableColumn<T>`.
 */
@Component({
  selector: 'app-data-table',
  standalone: true,
  imports: [
    TranslateModule,
    MatButtonModule,
    MatCardModule,
    MatDialogModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressSpinnerModule,
    MatTooltipModule,
    DataGridComponent,
  ],
  templateUrl: './data-table.component.html',
  styleUrl: './data-table.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DataTableComponent<T> {
  private readonly dialog = inject(MatDialog);
  private readonly destroyRef = inject(DestroyRef);
  private readonly translate = inject(TranslateService);
  private readonly document = inject(DOCUMENT);

  /** Filas que se muestran. */
  readonly data = input.required<readonly T[]>();
  /** Configuración tipada de columnas. */
  readonly columns = input.required<readonly DataTableColumn<T>[]>();
  /** Muestra el estado de carga sin desmontar la tabla. */
  readonly loading = input(false);
  /** Orden inicial, por ejemplo `{ active: 'amount', direction: 'desc' }`. */
  readonly defaultSort = input<DataTableSort | null>(null);
  /** Altura máxima del contenedor con scroll. */
  readonly maxHeight = input('var(--default-table-height)');
  /** Título opcional de la tarjeta. */
  readonly title = input('');
  /** Subtítulo opcional de la tarjeta. */
  readonly subtitle = input('');
  /** Clave i18n del mensaje cuando no hay filas. */
  readonly emptyMessage = input('table.no_data');
  /** Clave i18n del mensaje cuando los filtros no devuelven filas. */
  readonly noResultsMessage = input('table.no_results');
  /** Clave i18n de un error de carga; vacío para ocultar el aviso. */
  readonly errorMessage = input('');
  /** Permite seleccionar una fila con clic, Enter o Espacio. */
  readonly selectable = input(false);
  /** Devuelve una fila full-width para mostrar el detalle expandido de una fila maestra. */
  readonly detailRow = input<((row: T) => T | null)>();
  readonly fullWidthCellRenderer = input<Type<unknown>>();
  readonly fullWidthCellRendererParams = input<unknown>();
  readonly getRowHeight = input<GetRowHeight<T>>();
  readonly isFullWidthRow = input<IsFullWidthRow<T>>();
  readonly showEdit = input(true);
  readonly showSearch = input(true);
  readonly showExport = input(true);
  readonly showAdd = input(false);
  readonly addLabel = input('common.add');
  readonly showRefresh = input(false);
  readonly showDuplicate = input(false);
  readonly confirmDuplicate = input(true);
  readonly duplicateLabel = input('common.duplicate');
  readonly showDelete = input(true);
  readonly confirmDelete = input(true);
  /** Clase CSS extra para la tarjeta (equivalente a `tableClass` de generic-table). */
  readonly tableClass = input('');
  /** Nombre base del CSV; si está vacío se usa el título traducido. */
  readonly exportFilename = input('');

  /** El consumidor recibe la fila y decide qué hacer. */
  readonly edit = output<T>();
  /** Se emite solo después de confirmar en el diálogo. */
  readonly delete = output<T>();
  /** Se emite al pulsar el botón refrescar si `showRefresh` es `true`. */
  readonly refresh = output<void>();
  /** Se emite al confirmar duplicar (o directamente si `confirmDuplicate=false`). */
  readonly duplicate = output<T>();
  /** Se emite al seleccionar una fila si `selectable` es `true`. */
  readonly rowSelect = output<T>();
  /** Se emite al pulsar «Añadir» si `showAdd` es `true`. */
  readonly add = output<void>();

  readonly searchTerm = signal('');
  readonly filteredCount = signal(0);

  private readonly filteredRows = signal<readonly T[]>([]);
  private readonly cellDirectives = contentChildren(DataTableCellDirective, { descendants: true });
  private readonly exportNumberFormat = new Intl.NumberFormat('es-ES', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 8,
    useGrouping: false,
  });
  readonly gridRows = computed(() => {
    const matches = [...this.data()];
    const detailRow = this.detailRow();
    return detailRow
      ? matches.flatMap(row => {
        const detail = detailRow(row);
        return detail === null ? [row] : [row, detail];
      })
      : matches;
  });

  readonly gridDefaultSort = computed(() => {
    const explicit = this.defaultSort();
    if (explicit) {
      return { field: explicit.active, direction: explicit.direction };
    }
    const dateColumn = this.columns().find(column => column.type === 'date');
    return dateColumn ? { field: dateColumn.field, direction: 'desc' as const } : null;
  });

  readonly hasActions = computed(() => this.showEdit() || this.showDelete() || this.showDuplicate());

  readonly hasFooter = computed(() => this.columns().some((column) => this.isSumColumn(column)));

  /** Primera columna no sumable: ahí se pinta la etiqueta «Total». */
  readonly totalLabelColumn = computed(() => {
    const columns = this.columns();
    return columns.find((column) => !this.isSumColumn(column))?.field ?? null;
  });

  readonly footerTotals = computed(() => {
    const totals = new Map<string, DataTableFooterTotal>();
    const rows = this.filteredRows();
    for (const column of this.columns()) {
      if (!this.isSumColumn(column)) {
        continue;
      }
      let total = 0;
      const currencies = new Set<string>();
      for (const row of rows) {
        const amount = this.numberValue(row, column);
        if (amount === null) {
          continue;
        }
        total += amount;
        currencies.add(this.currencyFor(row, column));
      }
      totals.set(column.field, {
        total,
        mixed: currencies.size > 1,
        currency: [...currencies][0] ?? column.currency ?? 'EUR',
      });

    }
    return totals;
  });

  readonly gridColumnDefs = computed<ColDef<T>[]>(() => {
    const definitions = this.columns().map((column): ColDef<T> => ({
      colId: column.field,
      valueGetter: (params: ValueGetterParams<T>) =>
        params.data ? params.data[column.field] : null,
      filterValueGetter: column.type === 'category'
        ? params => params.data
          ? this.translate.instant(this.textValue(params.data, column))
          : null
        : undefined,
      headerName: this.translate.instant(column.header),
      sortable: column.sortable !== false,
      filter: this.gridFilter(column),
      filterParams: column.type === 'date'
        ? {
            comparator: (filterDate: Date, cellValue: unknown) => {
              const date = this.toDate(cellValue);
              if (!date) {
                return -1;
              }
              const day = new Date(date.getFullYear(), date.getMonth(), date.getDate());
              return day.getTime() - filterDate.getTime();
            },
          }
        : undefined,
      comparator: (
        first: unknown,
        second: unknown,
        firstNode: IRowNode<T>,
        secondNode: IRowNode<T>,
      ) =>
        this.compareColumnValues(column, first, second, firstNode?.data, secondNode?.data),
      getQuickFilterText: params =>
        params.data
          ? this.translate.instant(this.textValue(params.data, column))
          : '',
      cellRenderer: DataTableCellRendererComponent,
      autoHeight: column.autoHeight,
      wrapText: column.wrapText,
      cellRendererParams: (params: ICellRendererParams<T>): DataTableCellRendererParams<T> => ({
        ...params,
        dataColumn: column,
        cellTemplate: this.cellTemplates().get(column.field) ?? null,
        translateService: this.translate,
      }),
      cellClass: params => params.data ? this.cellClass(params.data, column) : this.alignClass(column),
      minWidth: this.widthInPixels(column.minWidth),
      flex: 1,
      pinned: this.columns().length > 4 && this.columns()[0] === column ? 'left' : undefined,
    }));

    if (this.hasActions()) {
      definitions.push({
        colId: 'actions',
        headerName: this.translate.instant('common.actions'),
        sortable: false,
        filter: false,
        floatingFilter: false,
        pinned: 'right',
        width: 140,
        minWidth: 120,
        maxWidth: 170,
        cellRenderer: DataTableActionsRendererComponent,
        cellRendererParams: (params: ICellRendererParams<T>): DataTableActionsRendererParams<T> => ({
          ...params,
          showEdit: this.showEdit(),
          showDelete: this.showDelete(),
          showDuplicate: this.showDuplicate(),
          onEdit: row => this.onEdit(row),
          onDelete: row => this.onDelete(row),
          onDuplicate: row => this.onDuplicate(row),
          translateService: this.translate,
        }),
      });
    }

    return definitions;
  });

  readonly gridSumColumns = computed<readonly DataGridSumColumn<T>[]>(() =>
    this.columns()
      .filter(column => this.isSumColumn(column))
      .map(column => ({
        field: column.field,
        value: row => this.numberValue(row, column) ?? 0,
        currency: row => this.currencyFor(row, column),
      })),
  );

  private readonly cellTemplates = computed(() => {
    const templates = new Map<string, TemplateRef<DataTableCellContext<T>>>();
    for (const directive of this.cellDirectives()) {
      templates.set(
        directive.field(),
        directive.template as TemplateRef<DataTableCellContext<T>>,
      );
    }
    return templates;
  });

  constructor() {
    effect(() => {
      const rows = this.data();
      this.filteredRows.set(rows);
      this.filteredCount.set(rows.length);
    });

  }

  value(row: T, column: DataTableColumn<T>): unknown {
    return row[column.field];
  }

  textValue(row: T, column: DataTableColumn<T>): string {
    const value = this.value(row, column);
    if (column.formatter) {
      return column.formatter(value, row);
    }
    if (value === null || value === undefined || value === '') {
      return '—';
    }
    return String(value);
  }

  numberValue(row: T, column: DataTableColumn<T>): number | null {
    return this.toNumber(this.value(row, column));
  }

  dateValue(row: T, column: DataTableColumn<T>): Date | null {
    return this.toDate(this.value(row, column));
  }

  currencyFor(row: T, column: DataTableColumn<T>): string {
    if (column.currencyField) {
      const value = row[column.currencyField];
      if (typeof value === 'string' && value.trim() !== '') {
        return value;
      }
    }
    return column.currency ?? 'EUR';
  }

  /** `digitsInfo` del pipe `currency`: 2 decimales como mínimo y los de la columna de máximo. */
  digitsInfo(column: DataTableColumn<T>): string {
    return `1.2-${Math.max(2, column.decimals ?? 2)}`;
  }

  alignClass(column: DataTableColumn<T>): string {
    const align =
      column.align ?? (column.type === 'amount' || column.type === 'percentage' ? 'right' : 'left');
    return `align-${align}`;
  }

  cellClass(row: T, column: DataTableColumn<T>): string[] {
    const classes = [this.alignClass(column)];
    if (column.type !== 'amount' || column.tone === 'neutral') {
      return classes;
    }

    const amount = this.numberValue(row, column);
    if (column.tone === 'positive') {
      classes.push('amount-positive');
    } else if (column.tone === 'negative') {
      classes.push('amount-negative');
    } else if (amount !== null && amount !== 0) {
      classes.push(amount < 0 ? 'amount-negative' : 'amount-positive');
    }
    return classes;
  }

  isSumColumn(column: DataTableColumn<T>): boolean {
    if (column.footer === 'none') {
      return false;
    }
    if (column.footer === 'sum') {
      return true;
    }
    return column.type === 'amount';
  }

  isTotalLabelColumn(column: DataTableColumn<T>): boolean {
    return this.totalLabelColumn() === column.field;
  }

  footerTotal(column: DataTableColumn<T>): number {
    return this.footerTotals().get(column.field)?.total ?? 0;
  }

  footerMixed(column: DataTableColumn<T>): boolean {
    return this.footerTotals().get(column.field)?.mixed ?? false;
  }

  footerCurrency(column: DataTableColumn<T>): string {
    return this.footerTotals().get(column.field)?.currency ?? column.currency ?? 'EUR';
  }

  onSearchInput(event: Event): void {
    const target = event.target;
    if (!(target instanceof HTMLInputElement)) {
      return;
    }
    this.searchTerm.set(target.value);
  }

  clearSearch(): void {
    this.searchTerm.set('');
  }

  onFilteredRowsChange(rows: readonly T[]): void {
    const sourceRows = new Set(this.data());
    const filteredRows = rows.filter((row) => sourceRows.has(row));
    this.filteredRows.set(filteredRows);
    this.filteredCount.set(filteredRows.length);
  }

  onEdit(row: T): void {
    this.edit.emit(row);
  }

  onDelete(row: T): void {
    if (!this.confirmDelete()) {
      this.delete.emit(row);
      return;
    }

    const data: ConfirmDialogData = {
      title: 'table.confirm_delete_title',
      message: 'table.confirm_delete_message',
      confirmLabel: 'common.delete',
      cancelLabel: 'common.cancel',
      destructive: true,
    };

    this.dialog
      .open<ConfirmDialogComponent, ConfirmDialogData, boolean>(ConfirmDialogComponent, {
        data,
        role: 'alertdialog',
        autoFocus: 'dialog',
        restoreFocus: true,
      })
      .afterClosed()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((confirmed) => {
        if (confirmed === true) {
          this.delete.emit(row);
        }
      });
  }

  onAdd(): void {
    this.add.emit();
  }

  onRefresh(): void {
    this.refresh.emit();
  }

  onDuplicate(row: T): void {
    this.duplicate.emit(row);
  }

  onRowClick(row: T): void {
    if (this.selectable()) {
      this.rowSelect.emit(row);
    }
  }

  onRowKeydown(row: T, event: KeyboardEvent): void {
    if (!this.selectable() || (event.key !== 'Enter' && event.key !== ' ')) {
      return;
    }
    const target = event.target;
    if (
      target instanceof HTMLElement &&
      target.closest('button, a, input, textarea, select, [role="button"]')
    ) {
      return;
    }
    event.preventDefault();
    this.rowSelect.emit(row);
  }

  /** Devuelve el CSV completo (con BOM) de las filas filtradas y ordenadas. */
  buildCsv(): string {
    const columns = this.columns();
    const header = columns.map((column) =>
      this.csvCell(this.translate.instant(column.header)),
    );
    const rows = this.filteredRows().map((row) =>
      columns.map((column) => this.csvCell(this.exportValue(row, column))),
    );
    return `\uFEFF${[header, ...rows].map((cells) => cells.join(';')).join('\r\n')}`;
  }

  exportCsv(): void {
    if (this.filteredCount() === 0) {
      return;
    }
    const blob = new Blob([this.buildCsv()], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = this.document.createElement('a');
    link.href = url;
    link.download = this.exportFilenameFor();
    link.style.display = 'none';
    this.document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  private gridFilter(column: DataTableColumn<T>): string | false {
    if (column.filterable === false) {
      return false;
    }
    switch (column.type) {
      case 'date':
        return 'agDateColumnFilter';
      case 'amount':
      case 'percentage':
        return 'agNumberColumnFilter';
      default:
        return 'agTextColumnFilter';
    }
  }

  private compareColumnValues(
    column: DataTableColumn<T>,
    first: unknown,
    second: unknown,
    firstRow: T | undefined,
    secondRow: T | undefined,
  ): number {
    if (column.type === 'date') {
      return (this.toDate(first)?.getTime() ?? 0) - (this.toDate(second)?.getTime() ?? 0);
    }
    if (column.type === 'amount' || column.type === 'percentage') {
      return (this.toNumber(first) ?? 0) - (this.toNumber(second) ?? 0);
    }
    const firstValue = firstRow ? this.textValue(firstRow, column) : String(first ?? '');
    const secondValue = secondRow ? this.textValue(secondRow, column) : String(second ?? '');
    return compararEs(
      this.translate.instant(firstValue),
      this.translate.instant(secondValue),
    );
  }

  private widthInPixels(minWidth: string | undefined): number | undefined {
    if (!minWidth) {
      return undefined;
    }
    const value = Number.parseFloat(minWidth);
    if (!Number.isFinite(value)) {
      return undefined;
    }
    return minWidth.endsWith('rem') ? value * 16 : value;
  }

  private exportValue(row: T, column: DataTableColumn<T>): string {
    const value = this.value(row, column);
    if (value === null || value === undefined || value === '') {
      return '';
    }
    if (column.formatter) {
      return this.translate.instant(column.formatter(value, row));
    }

    switch (column.type) {
      case 'date': {
        const date = this.toDate(value);
        return date ? this.formatDate(date) : '';
      }
      case 'amount': {
        const amount = this.numberValue(row, column);
        return amount === null ? '' : this.exportNumberFormat.format(amount);
      }
      case 'percentage': {
        const percentage = this.numberValue(row, column);
        return percentage === null ? '' : `${this.exportNumberFormat.format(percentage)} %`;
      }
      default:
        return this.translate.instant(String(value));
    }
  }

  private csvCell(value: string): string {
    return `"${value.replace(/"/g, '""')}"`;
  }

  private exportFilenameFor(): string {
    const raw =
      this.exportFilename() ||
      (this.title() ? this.translate.instant(this.title()) : this.translate.instant('table.export_default'));
    const base =
      raw
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .replace(/[^\p{L}\p{N}_-]+/gu, '-')
        .replace(/^-+|-+$/g, '')
        .toLocaleLowerCase('es') || 'datos';
    const today = new Date();
    const stamp = `${today.getFullYear()}-${this.pad(today.getMonth() + 1)}-${this.pad(today.getDate())}`;
    return `${base}-${stamp}.csv`;
  }

  private formatDate(date: Date): string {
    return `${this.pad(date.getDate())}/${this.pad(date.getMonth() + 1)}/${date.getFullYear()}`;
  }

  private pad(value: number): string {
    return String(value).padStart(2, '0');
  }

  private toDate(value: unknown): Date | null {
    if (value instanceof Date) {
      return Number.isNaN(value.getTime()) ? null : value;
    }
    if (typeof value === 'string') {
      const dateOnly = /^(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?$/.exec(value);
      if (dateOnly) {
        const date = new Date(
          Number(dateOnly[1]),
          Number(dateOnly[2]) - 1,
          Number(dateOnly[3]),
        );
        return Number.isNaN(date.getTime()) ? null : date;
      }
    }
    if (typeof value === 'string' || typeof value === 'number') {
      const date = new Date(value);
      return Number.isNaN(date.getTime()) ? null : date;
    }
    return null;
  }

  private toNumber(value: unknown): number | null {
    if (typeof value === 'number') {
      return Number.isFinite(value) ? value : null;
    }
    if (typeof value === 'string' && value.trim() !== '') {
      const parsed = Number(value);
      return Number.isFinite(parsed) ? parsed : null;
    }
    return null;
  }
}
