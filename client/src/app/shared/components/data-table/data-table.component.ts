import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  DOCUMENT,
  TemplateRef,
  ViewChild,
  AfterViewInit,
  computed,
  contentChildren,
  effect,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { CurrencyPipe, DatePipe, DecimalPipe, NgClass, NgTemplateOutlet } from '@angular/common';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatPaginator, MatPaginatorModule } from '@angular/material/paginator';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSelectModule } from '@angular/material/select';
import { MatSort, MatSortModule } from '@angular/material/sort';
import { MatTableDataSource, MatTableModule } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { ConfirmDialogComponent, ConfirmDialogData } from '../confirm-dialog/confirm-dialog.component';
import { DataTableCellDirective } from './data-table-cell.directive';
import {
  DataTableColumn,
  DataTableCellContext,
  DataTableFilterPrimitive,
  DataTableFilterValue,
  DataTableFooterTotal,
  DataTableSort,
} from './data-table.types';

interface DateRangeControls {
  start: FormControl<Date | null>;
  end: FormControl<Date | null>;
}

/**
 * Tabla de datos reutilizable sobre Angular Material.
 *
 * Incluye orden, paginación, estados de carga/vacío, columnas fijas, filtros
 * por columna, buscador global, totales sobre los datos filtrados y exportación
 * CSV. Las columnas y sus valores están tipados con `DataTableColumn<T>`.
 */
@Component({
  selector: 'app-data-table',
  standalone: true,
  imports: [
    NgClass,
    NgTemplateOutlet,
    CurrencyPipe,
    DatePipe,
    DecimalPipe,
    ReactiveFormsModule,
    TranslateModule,
    MatButtonModule,
    MatCardModule,
    MatDatepickerModule,
    MatDialogModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatPaginatorModule,
    MatProgressSpinnerModule,
    MatSelectModule,
    MatSortModule,
    MatTableModule,
    MatTooltipModule,
  ],
  templateUrl: './data-table.component.html',
  styleUrl: './data-table.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DataTableComponent<T> implements AfterViewInit {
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
  /** Tamaño de página inicial. */
  readonly pageSize = input(20);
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
  private readonly filterVersion = signal(0);
  private readonly cellDirectives = contentChildren(DataTableCellDirective, { descendants: true });
  private readonly viewReady = signal(false);
  private readonly dateRangeGroups = new Map<string, FormGroup<DateRangeControls>>();
  private readonly exportNumberFormat = new Intl.NumberFormat('es-ES', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 8,
    useGrouping: false,
  });
  private matSort: MatSort | null = null;

  @ViewChild(MatPaginator)
  set paginator(paginator: MatPaginator | undefined) {
    this.dataSource.paginator = paginator ?? null;
  }

  @ViewChild(MatSort)
  set sort(sort: MatSort | undefined) {
    this.matSort = sort ?? null;
    this.dataSource.sort = sort ?? null;
  }

  readonly displayedColumns = computed<string[]>(() => {
    const fields = this.columns().map((column) => column.field);
    return this.hasActions() ? [...fields, 'actions'] : fields;
  });

  readonly hasActions = computed(() => this.showEdit() || this.showDelete() || this.showDuplicate());

  /** Con más de 4 columnas la primera pasa a ser fija. */
  readonly stickyFirst = computed(() => this.columns().length > 4);

  readonly pageSizeOptions = computed(() => {
    const size = Math.max(1, this.pageSize());
    return [...new Set([size, 10, 20, 25, 50, 100])].sort((a, b) => a - b);
  });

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
    return (columns.find((column) => !this.isSumColumn(column)) ?? columns[0])?.field ?? null;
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
    this.dataSource.sortingDataAccessor = (row, field) => this.sortValue(row, field);
    this.dataSource.filterPredicate = (row) => {
      return this.customFilter()(row) && this.matchesFilters(row);
    };

    effect(() => {
      this.dataSource.data = [...this.data()];
      this.syncFiltered();
    });

    effect(() => {
      if (!this.viewReady()) {
        return;
      }
      this.applyDefaultSort();
    });
  }

  ngAfterViewInit(): void {
    this.applyDefaultSort();
    this.viewReady.set(true);
  }

  isSortable(column: DataTableColumn<T>): boolean {
    return column.sortable !== false;
  }

  cellTemplate(field: string): TemplateRef<DataTableCellContext<T>> | null {
    return this.cellTemplates().get(field) ?? null;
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
    if (column.type !== 'amount' || !column.tone || column.tone === 'neutral') {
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

  private syncFiltered(): void {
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

  private applyDefaultSort(): void {
    const sort = this.defaultSort();
    const matSort = this.matSort;
    if (!sort || !matSort) {
      return;
    }
    if (
      !this.columns().some(
        (column) => column.field === sort.active && column.sortable !== false,
      )
    ) {
      return;
    }
    if (matSort.active === sort.active && matSort.direction === sort.direction) {
      return;
    }
    matSort.sort({ id: sort.active, start: sort.direction, disableClear: true });
  }

  private sortValue(row: T, field: string): string | number {
    const column = this.columnMap().get(field);
    if (!column) {
      return '';
    }

    const value = this.value(row, column);
    if (value === null || value === undefined) {
      return '';
    }

    switch (column.type) {
      case 'date':
        return this.toDate(value)?.getTime() ?? 0;
      case 'amount':
      case 'percentage':
        return this.numberValue(row, column) ?? 0;
      case 'category':
        return this.translate.instant(this.textValue(row, column)).toLocaleLowerCase('es');
      default:
        return this.translate.instant(String(value)).toLocaleLowerCase('es');
    }
  }

  private sortedFilteredRows(): T[] {
    const rows = [...this.dataSource.filteredData];
    const sort = this.matSort;
    if (!sort || !sort.active || !sort.direction) {
      return rows;
    }
    return this.dataSource.sortData(rows, sort);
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
