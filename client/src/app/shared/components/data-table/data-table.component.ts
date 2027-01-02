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
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSelectModule } from '@angular/material/select';
import { MatTableDataSource } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import {
  ColDef,
  ICellRendererParams,
  IRowNode,
  PostSortRowsParams,
  ValueGetterParams,
} from 'ag-grid-community';
import type { GetRowHeight, IsFullWidthRow } from 'ag-grid-community';

import { ConfirmDialogComponent, ConfirmDialogData } from '../confirm-dialog/confirm-dialog.component';
import { DataGridComponent, DataGridSumColumn } from '../data-grid/data-grid.component';
import { SearchableSelectComponent } from '../searchable-select/searchable-select.component';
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
  DataTableFilterPrimitive,
  DataTableFilterValue,
  DataTableFooterTotal,
  DataTableSort,
  DataTableTreeConfig,
} from './data-table.types';
import { filterTreeRows, flattenTreeRows, reorderTreeRows, TreeRow } from './tree-rows';

interface DateRangeControls {
  start: FormControl<Date | null>;
  end: FormControl<Date | null>;
}

/**
 * Tabla CRUD reutilizable sobre AG Grid Community.
 *
 * Incluye orden, paginación, estados de carga/vacío, columnas fijas, filtros
 * por columna, buscador global, totales sobre los datos filtrados y exportación
 * CSV. Las columnas y sus valores están tipados con `DataTableColumn<T>`.
 */
@Component({
  selector: 'app-data-table',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    TranslateModule,
    MatButtonModule,
    MatCardModule,
    MatDatepickerModule,
    MatDialogModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressSpinnerModule,
    MatSelectModule,
    MatTooltipModule,
    DataGridComponent,
    SearchableSelectComponent,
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
  readonly showFilters = input(true);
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
  /** Predicado personalizado que se ejecuta además de los filtros internos. */
  readonly customFilter = input<(row: T) => boolean>((_: T) => true);
  /** Nombre base del CSV; si está vacío se usa el título traducido. */
  readonly exportFilename = input('');
  /** Configuración opcional de árbol manual; sin ella la tabla es plana. */
  readonly tree = input<DataTableTreeConfig<T>>();
  /** Decide qué filas muestran acciones cuando se usa un árbol. */
  readonly showActionsFor = input<(row: T) => boolean>();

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

  readonly dataSource = new MatTableDataSource<T>([]);
  readonly searchTerm = signal('');
  readonly filtersOpen = signal(false);
  readonly filterState = signal<Record<string, DataTableFilterValue>>({});
  readonly filteredCount = signal(0);

  private readonly filteredRows = signal<readonly T[]>([]);
  private readonly openTreeIds = signal<ReadonlySet<string>>(new Set());
  private readonly filterVersion = signal(0);
  private readonly cellDirectives = contentChildren(DataTableCellDirective, { descendants: true });
  private readonly dateRangeGroups = new Map<string, FormGroup<DateRangeControls>>();
  private readonly exportNumberFormat = new Intl.NumberFormat('es-ES', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 8,
    useGrouping: false,
  });
  private readonly allTreeRows = computed(() => {
    const config = this.tree();
    return config
      ? flattenTreeRows(this.data(), config.getId, config.getChildren, new Set(this.allTreeIds(config)), config.rowFields)
      : [];
  });

  private readonly treeMatchingRows = computed(() => {
    const config = this.tree();
    if (!config) return [];
    return filterTreeRows(
      this.allTreeRows(),
      row => this.customFilter()(row as T) && this.matchesFilters(row as T),
    );
  });

  readonly gridFilteredRows = computed<T[]>(() => {
    const tree = this.tree();
    if (tree) {
      let rows: TreeRow<T>[];
      if (this.hasActiveFilters()) {
        rows = this.treeMatchingRows();
      } else {
        this.allTreeRows();
        rows = flattenTreeRows(
          this.data(), tree.getId, tree.getChildren, this.openTreeIds(), tree.rowFields,
        );
      }
      return reorderTreeRows(this.withTreeDetails(rows)) as T[];
    }
    const matches = this.data().filter(row =>
      this.customFilter()(row) && this.matchesColumnFilters(row),
    );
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

  readonly filterableColumns = computed(() =>
    this.columns().filter((column) => column.filterable !== false),
  );

  readonly activeFilterCount = computed(
    () => Object.values(this.filterState()).filter((filter) => this.hasFilterValue(filter)).length,
  );

  readonly hasActiveFilters = computed(
    () => this.searchTerm().trim() !== '' || this.activeFilterCount() > 0,
  );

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
      headerName: this.translate.instant(column.header),
      sortable: column.sortable !== false,
      filter: this.tree() ? false : this.gridFilter(column),
      floatingFilter: this.tree() ? false : undefined,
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
        treeInfo: this.tree() ? row => this.treeRowInfo(row) : undefined,
        isTreeFirstColumn: this.tree() && this.columns()[0] === column,
        onTreeToggle: row => this.toggleTreeRow(row),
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
          onEdit: row => this.onEdit(this.sourceFor(row)),
          onDelete: row => this.onDelete(this.sourceFor(row)),
          onDuplicate: row => this.onDuplicate(this.sourceFor(row)),
          translateService: this.translate,
          showActionsFor: row => this.canShowActions(row),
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
        value: row => this.isTreeRoot(row) ? this.numberValue(row, column) ?? 0 : 0,
        currency: row => this.currencyFor(row, column),
      })),
  );

  readonly gridPostSortRows = (params: PostSortRowsParams<T>): void => {
    if (!this.tree()) return;
    const rows = params.nodes
      .filter(node => node.data)
      .map(node => this.treeRow(node.data!))
      .filter((row): row is TreeRow<T> => row !== null);
    const ordered = reorderTreeRows(rows);
    const nodesById = new Map(
      params.nodes.map(node => [this.treeRow(node.data!)?.treeId, node]),
    );
    params.nodes.splice(
      0,
      params.nodes.length,
      ...ordered.map(row => nodesById.get(row.treeId)!).filter(Boolean),
    );
  };

  readonly treeGetRowId = (params: { data: T }): string => this.treeRow(params.data)?.treeId ?? '';

  private readonly columnMap = computed(
    () =>
      new Map<string, DataTableColumn<T>>(
        this.columns().map((column) => [column.field, column] as const),
      ),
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
    this.dataSource.filterPredicate = (row) => {
      return this.customFilter()(row) && this.matchesFilters(row);
    };

    effect(() => {
      this.dataSource.data = [...this.data()];
      this.syncFiltered();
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

  filterTextValue(field: string): string {
    return this.filterState()[field]?.text ?? '';
  }

  filterNumberValue(field: string, bound: 'min' | 'max'): string {
    return this.filterState()[field]?.[bound] ?? '';
  }

  filterSelectedValues(field: string): readonly DataTableFilterPrimitive[] {
    return this.filterState()[field]?.selected ?? [];
  }

  dateRangeGroup(field: string): FormGroup<DateRangeControls> {
    let group = this.dateRangeGroups.get(field);
    if (!group) {
      group = new FormGroup<DateRangeControls>({
        start: new FormControl<Date | null>(null),
        end: new FormControl<Date | null>(null),
      });
      this.dateRangeGroups.set(field, group);
    }
    return group;
  }

  onSearchInput(event: Event): void {
    const target = event.target;
    if (!(target instanceof HTMLInputElement)) {
      return;
    }
    this.searchTerm.set(target.value);
    this.applyFilters();
  }

  clearSearch(): void {
    this.searchTerm.set('');
    this.applyFilters();
  }

  toggleFilters(): void {
    this.filtersOpen.update((open) => !open);
  }

  onTextFilterInput(field: string, event: Event): void {
    const target = event.target;
    if (!(target instanceof HTMLInputElement)) {
      return;
    }
    this.updateFilter(field, { text: target.value });
  }

  onNumberFilterInput(field: string, bound: 'min' | 'max', event: Event): void {
    const target = event.target;
    if (!(target instanceof HTMLInputElement)) {
      return;
    }
    this.updateFilter(field, { [bound]: target.value });
  }

  onDateFilterChange(field: string, bound: 'from' | 'to', value: Date | null): void {
    this.updateFilter(field, { [bound]: value });
  }

  onCategoryFilterChange(field: string, values: unknown): void {
    const selected = Array.isArray(values)
      ? values.filter((value): value is DataTableFilterPrimitive =>
          this.isFilterPrimitive(value),
        )
      : [];
    this.updateFilter(field, { selected });
  }

  clearFilters(): void {
    for (const group of this.dateRangeGroups.values()) {
      group.reset({ start: null, end: null }, { emitEvent: false });
    }
    this.filterState.set({});
    this.searchTerm.set('');
    this.applyFilters();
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

  expandAll(): void {
    const config = this.tree();
    if (config) this.openTreeIds.set(new Set(this.allTreeIds(config)));
  }

  collapseAll(): void {
    this.openTreeIds.set(new Set());
  }

  toggleTreeRow(row: T): void {
    const treeRow = this.treeRow(row);
    if (!treeRow) return;
    const open = new Set(this.openTreeIds());
    if (open.has(treeRow.treeId)) open.delete(treeRow.treeId);
    else open.add(treeRow.treeId);
    this.openTreeIds.set(open);
  }

  treeRowInfo(row: T): { level: number; hasChildren: boolean; expanded: boolean } | null {
    const config = this.tree();
    const treeRow = this.treeRow(row);
    if (!config || !treeRow) return null;
    return {
      level: treeRow.level,
      hasChildren: config.getChildren(treeRow.source).length > 0,
      expanded: this.openTreeIds().has(treeRow.treeId),
    };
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
    const rows = this.sortedFilteredRows().map((row) =>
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

  private applyFilters(): void {
    if (this.hasActiveFilters()) {
      this.filterVersion.update((version) => version + 1);
      this.dataSource.filter = `filter-${this.filterVersion()}`;
    } else {
      this.dataSource.filter = '';
    }
    this.syncFiltered();
  }

  private canShowActions(row: T): boolean {
    return this.showActionsFor()?.(this.sourceFor(row)) ?? true;
  }

  private isTreeRoot(row: T): boolean {
    return this.treeRow(row)?.level === 0;
  }

  private sourceFor(row: T): T {
    return (this.treeRow(row)?.source ?? row) as T;
  }

  private treeRow(row: T): TreeRow<T> | null {
    const value = row as T & Partial<TreeRow<T>>;
    return typeof value.treeId === 'string' && value.source !== undefined
      ? value as TreeRow<T>
      : null;
  }

  private allTreeIds(config: DataTableTreeConfig<T>): string[] {
    const ids: string[] = [];
    const visit = (row: T): void => {
      ids.push(String(config.getId(row)));
      for (const child of config.getChildren(row)) visit(child);
    };
    for (const root of this.data()) visit(root);
    return ids;
  }

  private withTreeDetails(rows: readonly TreeRow<T>[]): TreeRow<T>[] {
    const detailRow = this.detailRow();
    if (!detailRow) return [...rows];

    const result: TreeRow<T>[] = [];
    for (const row of rows) {
      result.push(row);
      const detail = detailRow(row.source);
      if (!detail) continue;
      result.push({
        ...(detail as unknown as Readonly<Record<string, unknown>>),
        treeId: `${row.treeId}:detail`,
        parentId: row.treeId,
        level: row.level + 1,
        source: detail,
      });
    }
    return result;
  }

  private syncFiltered(): void {
    if (this.tree()) {
      const rows = this.treeMatchingRows()
        .filter(row => row.level === 0)
        .map(row => row.source);
      this.filteredRows.set(rows);
      this.filteredCount.set(rows.length);
      return;
    }
    const rows = this.dataSource.filteredData;
    this.filteredRows.set(rows);
    this.filteredCount.set(rows.length);
  }

  private updateFilter(field: string, patch: Partial<DataTableFilterValue>): void {
    this.filterState.update((state) => {
      const next = { ...state };
      const value: DataTableFilterValue = { ...next[field], ...patch };
      if (this.isFilterEmpty(value)) {
        delete next[field];
      } else {
        next[field] = value;
      }
      return next;
    });
    this.applyFilters();
  }

  private isFilterEmpty(filter: DataTableFilterValue): boolean {
    return !this.hasFilterValue(filter);
  }

  private hasFilterValue(filter: DataTableFilterValue): boolean {
    return (
      (filter.text?.trim() ?? '') !== '' ||
      (filter.min?.trim() ?? '') !== '' ||
      (filter.max?.trim() ?? '') !== '' ||
      (filter.from !== null && filter.from !== undefined) ||
      (filter.to !== null && filter.to !== undefined) ||
      (filter.selected?.length ?? 0) > 0
    );
  }

  private matchesFilters(row: T): boolean {
    const query = this.normalize(this.searchTerm().trim());
    if (query !== '') {
      const matches = this.columns().some((column) => {
        const value = this.value(row, column);
        if (value === null || value === undefined || value === '') {
          return false;
        }
        const text = this.textValue(row, column);
        const translated = this.translate.instant(text);
        return this.normalize(`${text} ${translated}`).includes(query);
      });
      if (!matches) {
        return false;
      }
    }

    return this.matchesColumnFilters(row);
  }

  private matchesColumnFilters(row: T): boolean {
    for (const [field, filter] of Object.entries(this.filterState())) {
      const column = this.columnMap().get(field);
      if (column && !this.matchesColumn(row, column, filter)) {
        return false;
      }
    }
    return true;
  }

  private matchesColumn(
    row: T,
    column: DataTableColumn<T>,
    filter: DataTableFilterValue,
  ): boolean {
    const text = filter.text?.trim() ?? '';
    if (text !== '') {
      const displayed = this.translate.instant(this.textValue(row, column));
      if (!this.normalize(displayed).includes(this.normalize(text))) {
        return false;
      }
    }

    if ((filter.selected?.length ?? 0) > 0) {
      const value = this.value(row, column);
      const selected = filter.selected ?? [];
      if (!selected.some((candidate) => this.filterValueEquals(candidate, value))) {
        return false;
      }
    }

    if (column.type === 'date') {
      const time = this.dateValue(row, column)?.getTime();
      if (time === undefined) {
        return false;
      }
      if (filter.from) {
        const from = new Date(filter.from);
        from.setHours(0, 0, 0, 0);
        if (time < from.getTime()) {
          return false;
        }
      }
      if (filter.to) {
        const to = new Date(filter.to);
        to.setHours(23, 59, 59, 999);
        if (time > to.getTime()) {
          return false;
        }
      }
    }

    if (column.type === 'amount' || column.type === 'percentage') {
      const value = this.numberValue(row, column);
      const min = this.parseFilterNumber(filter.min);
      const max = this.parseFilterNumber(filter.max);
      if (min !== null && (value === null || value < min)) {
        return false;
      }
      if (max !== null && (value === null || value > max)) {
        return false;
      }
    }

    return true;
  }

  private filterValueEquals(selected: DataTableFilterPrimitive, value: unknown): boolean {
    if (selected === value) {
      return true;
    }
    if (value === null || value === undefined) {
      return false;
    }
    return String(selected) === String(value);
  }

  private isFilterPrimitive(value: unknown): value is DataTableFilterPrimitive {
    return (
      typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean'
    );
  }

  private parseFilterNumber(value: string | undefined): number | null {
    const raw = value?.trim() ?? '';
    if (raw === '') {
      return null;
    }
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? parsed : null;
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

  private sortedFilteredRows(): T[] {
    const rows = this.tree()
      ? this.treeMatchingRows()
        .filter(row => row.level === 0)
        .map(row => row.source)
      : [...this.dataSource.filteredData];
    const sort = this.defaultSort() ?? (() => {
      const dateColumn = this.columns().find(column => column.type === 'date');
      return dateColumn ? { active: dateColumn.field, direction: 'desc' as const } : null;
    })();
    const column = sort ? this.columnMap().get(sort.active) : undefined;
    if (!sort || !column || column.sortable === false) {
      return rows;
    }
    const direction = sort.direction === 'asc' ? 1 : -1;
    return rows.sort((first, second) =>
      direction * this.compareColumnValues(
        column,
        this.value(first, column),
        this.value(second, column),
        first,
        second,
      ),
    );
  }

  private exportValue(row: T, column: DataTableColumn<T>): string {
    const value = this.value(row, column);
    if (value === null || value === undefined || value === '') {
      return '';
    }
    if (column.formatter) {
      const formatted = column.formatter(value, row);
      return formatted === '' ? '' : this.translate.instant(formatted);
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

  private normalize(value: string): string {
    return value
      .toLocaleLowerCase('es')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '');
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
