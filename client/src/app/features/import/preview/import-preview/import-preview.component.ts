import {
  Component,
  Input,
  Output,
  EventEmitter,
  OnChanges,
  OnDestroy,
  SimpleChanges,
  ViewChild,
} from '@angular/core';
import { CommonModule, DatePipe } from '@angular/common';
import { MatTableDataSource } from '@angular/material/table';
import { FormsModule } from '@angular/forms';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import {
  ColDef,
  GetRowIdParams,
  ICellRendererParams,
  ICellEditorParams,
  RowClassRules,
  ValueGetterParams,
} from 'ag-grid-community';

import { ImportTransaction } from '@import_models/import-transaction.model';
import { ExpenseCategoryBase } from '@expenses_models/ExpenseCategoryBase';
import { IncomeCategoryBase } from '@incomes_models/IncomeCategoryBase';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { SourceBase as Source } from '@finance_models/SourceBase';
import { InvestmentBase as Investment } from '@investments_models/InvestmentBase';
import { isDividendCategoryName } from '../../import-category.utils';
import { ExcelParserService } from '@import_services/excel-parser.service';
import { UtilsService } from '@utils/utils.service';
import { MATERIAL_IMPORTS } from '@utils/material.imports';
import { SourceEnum } from '@app/core/const/Source.enum';
import { DataGridComponent } from '@shared/data-grid/data-grid.component';
import { SearchableSelectComponent } from '@shared/searchable-select/searchable-select.component';
import { SearchableSelectCellEditorComponent, SearchableSelectEditorParams } from '@shared/searchable-select/searchable-select-cell-editor.component';
import { compararEs } from '@app/utils/ordenar-es';
import { ImportPreviewCheckboxRendererComponent } from './import-preview-checkbox-renderer.component';

interface ReversalPair {
  charge: ImportTransaction;
  reversal: ImportTransaction;
}

interface TransferPair {
  outflow: ImportTransaction;
  inflow: ImportTransaction;
}

type ImportTransactionType = 'expense' | 'income' | 'transfer';

/**
 * Review table for the Excel import flow (exception-first workflow).
 *
 * Owns: state filters, search, bulk category, per-row edits
 * (category/source/user/account/ignore/selection) and pagination.
 * Mutates the transactions it receives in place; the parent component
 * reads them at import time.
 */
@Component({
  selector: 'app-import-preview',
  standalone: true,
  imports: [
    CommonModule,
    TranslateModule,
    ...MATERIAL_IMPORTS,
    FormsModule,
    DataGridComponent,
    SearchableSelectComponent,
  ],
  // DatePipe is a @Pipe (not providedIn: 'root') — providing it here allows
  // the constructor injection used by activeFilterChips.
  providers: [DatePipe],
  templateUrl: './import-preview.component.html',
  styleUrl: './import-preview.component.scss',
})
export class ImportPreviewComponent implements OnChanges, OnDestroy {
  /** Parsed+categorized transactions (mutated in place by row edits). */
  @Input() transactions: ImportTransaction[] = [];
  @Input() expenseCategories: ExpenseCategoryBase[] = [];
  @Input() incomeCategories: IncomeCategoryBase[] = [];
  @Input() sources: Source[] = [];
  @Input() accounts: Account[] = [];
  @Input() investments: Investment[] = [];
  @Input() users: any[] = [];

  /** Fired when the user presses the import button. */
  @Output() importClick = new EventEmitter<void>();

  /** Loading state during import. */
  isImporting = false;

  dataSource: MatTableDataSource<ImportTransaction> = new MatTableDataSource<ImportTransaction>([]);
  readonly columnDefs: ColDef<ImportTransaction>[];
  readonly rowClassRules: RowClassRules<ImportTransaction> = {
    'row-nocat': params => params.data?.ignore_in_analysis !== true &&
      !params.data?.suggestedCategoryId && !params.data?.transfer_direction,
    'row-mismatch': params => params.data?.ignore_in_analysis !== true &&
      Boolean(params.data?.balanceMismatch),
    'row-transfer': params => params.data?.transfer_direction != null,
    'row-discarded': params => params.data?.ignore_in_analysis === true,
  };
  private readonly rowIds = new WeakMap<ImportTransaction, string>();
  private nextRowId = 0;
  readonly getRowId = (params: GetRowIdParams<ImportTransaction>): string => {
    let id = this.rowIds.get(params.data);
    if (!id) {
      id = `import-row-${++this.nextRowId}`;
      this.rowIds.set(params.data, id);
    }
    return id;
  };
  @ViewChild(DataGridComponent) private grid?: DataGridComponent<ImportTransaction>;
  searchTerm = '';
  stateFilter: 'all' | 'nocat' | 'mismatch' | 'ignored' = 'all';
  bulkType: 'expense' | 'income' = 'expense';
  bulkCategoryId: number | null = null;
  // ── Advanced filters (panel) ──
  advancedOpen = false;
  dateFrom: Date | null = null;
  dateTo: Date | null = null;
  amountMin: number | null = null;
  amountMax: number | null = null;
  typeFilter: 'all' | 'expense' | 'income' = 'all';
  accountFilterId: number | null = null;

  private searchTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(
    private excelParser: ExcelParserService,
    private utilsService: UtilsService,
    private datePipe: DatePipe,
    private translate: TranslateService,
  ) {
    this.columnDefs = this.buildColumnDefs();
  }

  private buildColumnDefs(): ColDef<ImportTransaction>[] {
    return [
      {
        colId: 'select',
        headerName: '',
        width: 48,
        minWidth: 48,
        maxWidth: 48,
        sortable: false,
        filter: false,
        floatingFilter: false,
        cellRenderer: ImportPreviewCheckboxRendererComponent,
        cellRendererParams: (params: ICellRendererParams<ImportTransaction>) => ({
          ...params,
          checked: (row: ImportTransaction) => row.selected,
          disabled: (row: ImportTransaction) =>
            row.ignore_in_analysis === true ||
            row.transfer_direction != null ||
            row.transfer_counterparty_account_id != null,
          onChange: (row: ImportTransaction, checked: boolean) => {
            row.selected = checked;
            this.updateDataSource([row]);
          },
        }),
      },
      // Columna fecha
      {
        colId: 'date',
        headerName: this.translate.instant('labels.date'),
        valueGetter: params => params.data?.date ?? '',
        valueFormatter: params => this.formatDate(params.value),
        comparator: (first: unknown, second: unknown) =>
          this.dateTime(first) - this.dateTime(second),
        filter: 'agDateColumnFilter',
        filterParams: {
          comparator: (filterDate: Date, cellValue: unknown) => {
            const date = this.dateTime(cellValue);
            const filterTime = new Date(
              filterDate.getFullYear(),
              filterDate.getMonth(),
              filterDate.getDate(),
            ).getTime();
            return date - filterTime;
          },
        },
        width: 140,
        minWidth: 140,
      },
      // Columna descripción
      {
        colId: 'description',
        headerName: this.translate.instant('labels.description'),
        field: 'description',
        comparator: (first: unknown, second: unknown) => compararEs(first, second),
        flex: 1,
        minWidth: 120,
        resizable: true,
      },
      // Columna tipo (Gasto, Ingreso o Traspaso)
      {
        colId: 'type',
        headerName: this.translate.instant('labels.type'),
        valueGetter: params => {
          return params.data ? this.transactionType(params.data) : '';
        },
        valueFormatter: params => this.translate.instant(`enum.type.${params.value}`),
        comparator: (first: unknown, second: unknown) => compararEs(
          this.translate.instant(`enum.type.${first}`),
          this.translate.instant(`enum.type.${second}`),
        ),
        editable: true,
        cellClass: 'editable-select-cell',
        cellEditor: SearchableSelectCellEditorComponent,
        cellEditorPopup: true,
        cellEditorParams: (params: ICellEditorParams<ImportTransaction>) => ({
          ...params,
          options: [
            { id: 'expense', name: this.translate.instant('enum.type.expense') },
            { id: 'income', name: this.translate.instant('enum.type.income') },
            { id: 'transfer', name: this.translate.instant('enum.type.transfer') },
          ],
          bindLabel: 'name',
          bindValue: 'id',
        }),
        filterValueGetter: params => this.translate.instant(
          `enum.type.${params.data ? this.transactionType(params.data) : ''}`,
        ),
        valueSetter: params => {
          if (
            !params.data ||
            (params.newValue !== 'expense' &&
              params.newValue !== 'income' &&
              params.newValue !== 'transfer')
          ) {
            return false;
          }
          this.setTransactionType(params.data, params.newValue);
          return true;
        },
        width: 100,
        minWidth: 100,
      },
      // Columna importe
      {
        colId: 'amount',
        headerName: this.translate.instant('labels.amount'),
        valueGetter: params => params.data?.amount ?? null,
        valueFormatter: params => this.formatMoney(params.value, params.data?.currency),
        filter: 'agNumberColumnFilter',
        cellClass: params => {
          if (typeof params.value !== 'number') return '';
          // Traspasos con color diferente
          if (params.data?.transfer_direction != null) return 'amount-transfer';
          // Gastos y ingresos
          return params.value < 0 ? 'amount-expense' : 'amount-income';
        },
        width: 110,
        minWidth: 110,
      },
      // Columna descartar (ignore_in_analysis) - siempre editable, NO source column needed
      {
        colId: 'analysis',
        headerName: this.translate.instant('excel_import.ignored'),
        width: 140,
        minWidth: 140,
        sortable: false,
        filterValueGetter: params => this.translate.instant(
          params.data?.ignore_in_analysis === true ? 'labels.yes' : 'labels.no',
        ),
        cellRenderer: ImportPreviewCheckboxRendererComponent,
        cellRendererParams: (params: ICellRendererParams<ImportTransaction>) => ({
          ...params,
          checked: (row: ImportTransaction) => row.ignore_in_analysis === true,
          disabled: (row: ImportTransaction) => false,
          onChange: (row: ImportTransaction, checked: boolean) =>
            this.onAnalyzableChange(row, !checked),
        }),
      },
      // Columna categoría
      this.selectColumn('category', 'labels.category',
        params => params.data?.suggestedCategoryId ?? null,
        row => this.getCategories(row),
        value => this.numberOrNull(value),
        (row, value) => {
          const categoryId = this.numberOrNull(value);
          if (categoryId === null) {
            row.suggestedCategoryId = null;
            row.suggestedCategoryName = null;
            row.investment_id = null;
          } else {
            this.onCategoryChange(row, categoryId);
          }
          this.updateDataSource([row]);
        },
        (value, row) => {
          if (!row) return '—';
          const categoryId = this.numberOrNull(value);
          if (categoryId === null) {
            return row.suggestedCategoryName ?? '—';
          }
          const category = this.getCategories(row).find(c => c.id === categoryId);
          return category?.name ?? '—';
        },
        'name',
        row => row.transfer_direction == null),
      // Columna source (Fuente)
      this.selectColumn('source', 'labels.source',
        params => params.data?.source_id ?? null,
        row => row.transfer_direction == null
          ? this.sources.filter(source => source.type === (
            row.amount < 0 ? SourceEnum.EXPENSE : SourceEnum.INCOME
          ))
          : [],
        value => this.numberOrNull(value),
        (row, value) => {
          row.source_id = this.numberOrNull(value);
          this.updateDataSource([row]);
        },
        (value, row) => this.sourceName(value),
        'name',
        row => row.transfer_direction == null),
      this.selectColumn(
        'interestInvestment',
        'excel_import.dividend_product',
        params => params.data?.investment_id ?? null,
        () => this.investmentOptions(),
        value => this.numberOrNull(value),
        (row, value) => {
          row.investment_id = this.numberOrNull(value);
          this.updateDataSource([row]);
        },
        value => this.investmentName(this.numberOrNull(value)),
        'name',
        row => this.isDividendRow(row),
      ),
      // Columna account (Cuenta de la transacción - desplegable con cuentas existentes)
      this.selectColumn('account', 'labels.account',
        params => params.data?.account_id ?? params.data?.suggestedAccountId ?? null,
        row => this.accounts,
        value => this.numberOrNull(value),
        (row, value) => {
          const accountId = this.numberOrNull(value);
          row.account_id = accountId;
          row.suggestedAccountId = accountId;
          this.updateDataSource([row]);
        },
        value => this.accountName(this.numberOrNull(value))),
      this.selectColumn(
        'transfer',
        'excel_import.transfer_destination',
        params => params.data?.transfer_counterparty_account_id ?? null,
        () => this.accounts,
        value => this.numberOrNull(value),
        (row, value) => this.setTransferForTransaction(row, this.numberOrNull(value)),
        value => {
          const accountId = this.numberOrNull(value);
          return accountId === null ? '—' : this.accountName(accountId);
        },
      ),
      // Columna user (Titular de la cuenta - para cuentas compartidas)
      this.selectColumn('user', 'labels.user',
        params => params.data?.user_id ?? null,
        row => {
          // Obtener la cuenta de la transacción
          const account = this.accounts.find(a => a.id === (row.account_id ?? row.suggestedAccountId));
          // Devolver los titulares de esa cuenta (o todos si la cuenta no trae titulares)
          const accountUsers = account?.users?.map(u => ({
            id: u.id,
            name: u.name,
            surname1: u.surname1,
            fullName: `${u.name ?? ''} ${u.surname1 ?? ''}`.trim()
          })) || [];
          if (accountUsers.length > 0) {
            return accountUsers;
          }
          return this.users.map(u => ({
            id: u.id,
            name: u.name,
            surname1: u.surname1,
            fullName: `${u.name ?? ''} ${u.surname1 ?? ''}`.trim()
          }));
        },
        value => this.numberOrNull(value),
        (row, value) => {
          row.user_id = this.numberOrNull(value);
          this.updateDataSource([row]);
        },
        (value, row) => {
          const userId = this.numberOrNull(value);
          if (!userId) return '—';
          return this.userName(userId);
        },
        'fullName'),
    ];
  }

  private selectColumn(
    colId: string,
    headerKey: string,
    valueGetter: (params: ValueGetterParams<ImportTransaction>) => unknown,
    options: (row: ImportTransaction) => readonly unknown[],
    valueParser: (value: unknown) => unknown,
    setValue: (row: ImportTransaction, value: unknown) => void,
    label: (value: unknown, row?: ImportTransaction) => string,
    bindLabel = 'name',
    canEdit?: (row: ImportTransaction) => boolean,
  ): ColDef<ImportTransaction> {
    return {
      colId,
      headerName: this.translate.instant(headerKey),
      editable: canEdit ? params => params.data ? canEdit(params.data) : false : true,
      cellClass: 'editable-select-cell',
      valueGetter,
      valueFormatter: params => label(params.value, params.data),
      comparator: (first: unknown, second: unknown, firstNode, secondNode) =>
        compararEs(
          label(first, firstNode?.data),
          label(second, secondNode?.data),
        ),
      filterValueGetter: params => label(params.getValue(colId), params.data),
      cellEditor: SearchableSelectCellEditorComponent,
      cellEditorPopup: true,
      cellEditorParams: (params: ICellEditorParams<ImportTransaction>): SearchableSelectEditorParams<ImportTransaction> => ({
        ...params,
        options: options(params.data),
        bindLabel,
        bindValue: 'id',
      }),
      valueParser: params => valueParser(params.newValue),
      valueSetter: params => {
        if (!params.data) {
          return false;
        }
        setValue(params.data, params.newValue);
        return true;
      },
      minWidth: colId === 'account' || colId === 'transfer' ? 190 : 160,
    };
  }

  private sourceName(value: unknown): string {
    const id = this.numberOrNull(value);
    return this.sources.find(source => source.id === id)?.name ?? '—';
  }

  private userName(value: unknown): string {
    const id = this.numberOrNull(value);
    if (id === null) return '—';
    const accountUser = this.accounts
      .flatMap(account => account.users ?? [])
      .find(item => item.id === id);
    const user = this.users.find(item => item.id === id) ?? accountUser;
    return user ? `${user.name ?? ''} ${user.surname1 ?? ''}`.trim() : '—';
  }

  private sourceId(value: unknown): number | null {
    return this.numberOrNull(value);
  }

  bulkCategoryOptions(): Array<{ id: number; name: string }> {
    const categories = this.bulkType === 'expense' ? this.expenseCategories : this.incomeCategories;
    return categories.flatMap(category =>
      typeof category.id === 'number' ? [{ id: category.id, name: category.name }] : [],
    );
  }

  setBulkCategory(value: unknown): void {
    this.bulkCategoryId = this.numberOrNull(value);
  }

  setBulkType(value: unknown): void {
    if (value === 'expense' || value === 'income') {
      this.bulkType = value;
      this.bulkCategoryId = null;
    }
  }

  setTypeFilter(value: unknown): void {
    if (value === 'all' || value === 'expense' || value === 'income') {
      this.typeFilter = value;
      this.updateDataSource();
    }
  }

  setAccountFilter(value: unknown): void {
    this.accountFilterId = this.numberOrNull(value);
    this.updateDataSource();
  }

  onGridSearch(value: string): void {
    this.searchTerm = value;
    this.applySearchDebounced(value);
  }

  private numberOrNull(value: unknown): number | null {
    if (value === null || value === undefined || value === '') {
      return null;
    }
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  private formatMoney(value: unknown, currency = 'EUR'): string {
    const amount = typeof value === 'number' ? value : Number(value);
    return Number.isFinite(amount)
      ? new Intl.NumberFormat('es-ES', { style: 'currency', currency }).format(amount)
      : '—';
  }

  private dateTime(value: unknown): number {
    const time = new Date(String(value ?? '')).getTime();
    return Number.isFinite(time) ? time : 0;
  }

  private formatDate(value: unknown): string {
    const date = new Date(String(value ?? ''));
    return Number.isNaN(date.getTime())
      ? '—'
      : `${String(date.getDate()).padStart(2, '0')}/${String(date.getMonth() + 1).padStart(2, '0')}/${date.getFullYear()}`;
  }

  ngOnChanges(changes: SimpleChanges): void {
    // New file loaded in the parent: reset review state. Guarded so async
    // inputs (categories, accounts...) arriving later don't wipe user filters.
    if (!changes['transactions']) {
      return;
    }
    this.searchTerm = '';
    this.stateFilter = 'all';
    this.advancedOpen = false;
    this.resetAdvancedFilters();
    this.updateDataSource();
  }

  ngOnDestroy(): void {
    if (this.searchTimer) {
      clearTimeout(this.searchTimer);
    }
  }

  // ── Exception counters ──

  get nocatCount(): number {
    return this.transactions.filter((t) =>
      t.ignore_in_analysis !== true && !t.suggestedCategoryId,
    ).length;
  }

  get mismatchCount(): number {
    return this.transactions.filter((t) =>
      t.ignore_in_analysis !== true && t.balanceMismatch,
    ).length;
  }

  get ignoredCount(): number {
    return this.transactions.filter((t) => t.ignore_in_analysis).length;
  }

  get selectedCount(): number {
    return this.transactions.filter((t) =>
      t.selected &&
      t.ignore_in_analysis !== true &&
      t.transfer_direction == null &&
      t.transfer_counterparty_account_id == null,
    ).length;
  }

  get reversalPairs(): ReversalPair[] {
    const groups = new Map<string, { charges: ImportTransaction[]; reversals: ImportTransaction[] }>();
    for (const transaction of this.transactions) {
      if (
        transaction.ignore_in_analysis === true ||
        transaction.transfer_direction != null
      ) continue;
      if (transaction.account_id == null || !/^\d{4}-\d{2}-\d{2}$/.test(transaction.date)) continue;
      const date = new Date(`${transaction.date}T00:00:00Z`);
      if (Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== transaction.date) continue;

      const cents = Math.round(Math.abs(transaction.amount) * 100);
      if (!Number.isSafeInteger(cents) || cents === 0 || Math.abs(Math.abs(transaction.amount) * 100 - cents) > 0.000001) continue;

      const description = this.utilsService.normalize(String(transaction.description ?? '')).replace(/\s+/g, ' ');
      const isCharge = transaction.amount < 0 && description === 'e s carrefour parquesol';
      const isReversal = transaction.amount > 0 && description === 'e s carrefour parquesol anulacion';
      if (!isCharge && !isReversal) continue;

      const key = JSON.stringify([transaction.account_id, transaction.card_id ?? null, transaction.date, cents]);
      const group = groups.get(key) ?? { charges: [], reversals: [] };
      (isCharge ? group.charges : group.reversals).push(transaction);
      groups.set(key, group);
    }

    return Array.from(groups.values())
      .filter((group) => group.charges.length === 1 && group.reversals.length === 1)
      .map((group) => ({ charge: group.charges[0], reversal: group.reversals[0] }));
  }

  get transferPairs(): TransferPair[] {
    const outflows = this.transactions.filter(t =>
      t.ignore_in_analysis !== true && t.transfer_direction == null &&
      t.amount < 0 && t.account_id != null &&
      t.transfer_counterparty_account_id == null &&
      /^\d{4}-\d{2}-\d{2}$/.test(t.date),
    );
    const inflows = this.transactions.filter(t =>
      t.ignore_in_analysis !== true && t.transfer_direction == null &&
      t.amount > 0 && t.account_id != null &&
      t.transfer_counterparty_account_id == null &&
      /^\d{4}-\d{2}-\d{2}$/.test(t.date),
    );
    const pairs: TransferPair[] = [];

    for (const outflow of outflows) {
      const candidates = inflows.filter(inflow =>
        inflow.account_id !== outflow.account_id
        && inflow.date === outflow.date
        && Math.abs(inflow.amount) === Math.abs(outflow.amount),
      );
      if (candidates.length === 1) {
        pairs.push({ outflow, inflow: candidates[0] });
      }
    }
    return pairs;
  }

  setTransferConfirmed(pair: TransferPair, confirmed: boolean): void {
    if (confirmed) {
      pair.outflow.transfer_counterparty_account_id = pair.inflow.account_id;
      pair.inflow.transfer_counterparty_account_id = pair.outflow.account_id;
      pair.outflow.transfer_direction = 'out';
      pair.inflow.transfer_direction = 'in';
      pair.outflow.ignore_in_analysis = false;
      pair.inflow.ignore_in_analysis = false;
      pair.outflow.selected = false;
      pair.inflow.selected = false;
    } else {
      pair.outflow.transfer_counterparty_account_id = null;
      pair.inflow.transfer_counterparty_account_id = null;
      pair.outflow.ignore_in_analysis = false;
      pair.inflow.ignore_in_analysis = false;
      pair.outflow.selected = true;
      pair.inflow.selected = true;
    }
    this.updateDataSource([pair.outflow, pair.inflow]);
  }

  private transactionType(transaction: ImportTransaction): ImportTransactionType {
    if (transaction.transfer_direction != null) {
      return 'transfer';
    }
    return transaction.amount < 0 ? 'expense' : 'income';
  }

  private setTransactionType(
    transaction: ImportTransaction,
    type: ImportTransactionType,
  ): void {
    if (this.transactionType(transaction) === type) {
      return;
    }

    transaction.transfer_counterparty_account_id = null;
    transaction.suggestedCategoryId = null;
    transaction.suggestedCategoryName = null;
    transaction.investment_id = null;

    if (type === 'transfer') {
      transaction.transfer_direction = transaction.amount < 0 ? 'out' : 'in';
      transaction.source_id = null;
      transaction.card_id = null;
      transaction.selected = false;
    } else {
      transaction.transfer_direction = null;
      transaction.amount = type === 'expense'
        ? -Math.abs(transaction.amount)
        : Math.abs(transaction.amount);
      const expectedSourceType = type === 'expense' ? SourceEnum.EXPENSE : SourceEnum.INCOME;
      const source = this.sources.find(item => item.id === transaction.source_id);
      if (transaction.source_id != null && source?.type !== expectedSourceType) {
        transaction.source_id = null;
      }
      if (type === 'income') {
        transaction.card_id = null;
      }
      transaction.selected = transaction.ignore_in_analysis !== true;
    }

    this.updateDataSource([transaction]);
  }

  setTransferForTransaction(transaction: ImportTransaction, counterpartyId: number | null): void {
    transaction.transfer_counterparty_account_id = counterpartyId;
    if (counterpartyId != null) {
      transaction.transfer_direction = transaction.amount < 0 ? 'out' : 'in';
      transaction.selected = false;
    } else {
      transaction.transfer_direction = null;
      transaction.selected = transaction.ignore_in_analysis !== true;
    }
    this.updateDataSource([transaction]);
  }

  setPairExcluded(pair: ReversalPair, excluded: boolean): void {
    for (const transaction of [pair.charge, pair.reversal]) {
      transaction.ignore_in_analysis = excluded;
      transaction.selected = !excluded;
    }
    this.updateDataSource([pair.charge, pair.reversal]);
  }

  accountName(accountId: number | null | undefined): string {
    return this.accounts.find((account) => account.id === accountId)?.name ?? String(accountId ?? '');
  }

  // ── Filters / search ──

  setStateFilter(state: 'all' | 'nocat' | 'mismatch' | 'ignored'): void {
    this.stateFilter = state;
    this.updateDataSource();
  }

  applySearch(term: string): void {
    this.searchTerm = term;
    this.updateDataSource();
  }

  /** Debounced search: avoids refiltering the table on every keystroke. */
  applySearchDebounced(term: string): void {
    if (this.searchTimer) {
      clearTimeout(this.searchTimer);
    }
    this.searchTimer = setTimeout(() => {
      this.searchTimer = null;
      this.applySearch(term);
    }, 250);
  }

  clearSearch(): void {
    if (this.searchTimer) {
      clearTimeout(this.searchTimer);
      this.searchTimer = null;
    }
    this.applySearch('');
  }

  private filteredTransactions(): ImportTransaction[] {
    let rows = this.transactions;
    if (this.stateFilter === 'nocat') {
      rows = rows.filter((t) =>
        t.ignore_in_analysis !== true && !t.suggestedCategoryId,
      );
    } else if (this.stateFilter === 'mismatch') {
      rows = rows.filter((t) =>
        t.ignore_in_analysis !== true && t.balanceMismatch,
      );
    } else if (this.stateFilter === 'ignored') {
      rows = rows.filter((t) => t.ignore_in_analysis);
    }
    // Advanced filters (panel)
    if (this.typeFilter === 'expense') {
      rows = rows.filter((t) => t.amount < 0);
    } else if (this.typeFilter === 'income') {
      rows = rows.filter((t) => t.amount >= 0);
    }
    if (this.dateFrom) {
      const from = this.dateFrom.getTime();
      rows = rows.filter((t) => new Date(t.date).getTime() >= from);
    }
    if (this.dateTo) {
      const to = this.endOfDay(this.dateTo);
      rows = rows.filter((t) => new Date(t.date).getTime() <= to);
    }
    if (this.amountMin !== null && this.amountMin !== undefined) {
      rows = rows.filter((t) => t.amount >= (this.amountMin as number));
    }
    if (this.amountMax !== null && this.amountMax !== undefined) {
      rows = rows.filter((t) => t.amount <= (this.amountMax as number));
    }
    if (this.accountFilterId !== null) {
      rows = rows.filter((t) => t.account_id === this.accountFilterId);
    }
    if (this.searchTerm.trim()) {
      const needle = this.utilsService.normalize(this.searchTerm.trim());
      if (needle) {
        rows = rows.filter((t) =>
          this.utilsService.normalize(String(t.description ?? '')).includes(needle)
        );
      }
    }
    return rows;
  }

  private endOfDay(date: Date): number {
    const copy = new Date(date.getTime());
    copy.setHours(23, 59, 59, 999);
    return copy.getTime();
  }

  // ── Active filter chips ──

  /** Rows currently visible after all filters (dataSource holds them all). */
  get visibleCount(): number {
    return this.dataSource.data.length;
  }

  get advancedFilterCount(): number {
    let count = 0;
    if (this.typeFilter !== 'all') count++;
    if (this.dateFrom) count++;
    if (this.dateTo) count++;
    if (this.amountMin !== null && this.amountMin !== undefined) count++;
    if (this.amountMax !== null && this.amountMax !== undefined) count++;
    if (this.accountFilterId !== null) count++;
    return count;
  }

  get activeFilterChips(): { label: string; params?: Record<string, unknown>; clear: () => void }[] {
    const chips: { label: string; params?: Record<string, unknown>; clear: () => void }[] = [];
    const remove = (clear: () => void) => () => {
      clear();
      this.updateDataSource();
    };
    if (this.typeFilter !== 'all') {
      chips.push({
        label: this.typeFilter === 'expense' ? 'expenses.title' : 'incomes.title',
        clear: remove(() => (this.typeFilter = 'all')),
      });
    }
    if (this.dateFrom) {
      chips.push({
        label: 'excel_import.from_date',
        params: { date: this.datePipe.transform(this.dateFrom, 'dd/MM/yyyy') },
        clear: remove(() => (this.dateFrom = null)),
      });
    }
    if (this.dateTo) {
      chips.push({
        label: 'excel_import.to_date',
        params: { date: this.datePipe.transform(this.dateTo, 'dd/MM/yyyy') },
        clear: remove(() => (this.dateTo = null)),
      });
    }
    if (this.amountMin !== null && this.amountMin !== undefined) {
      chips.push({
        label: `≥ ${this.amountMin} €`,
        clear: remove(() => (this.amountMin = null)),
      });
    }
    if (this.amountMax !== null && this.amountMax !== undefined) {
      chips.push({
        label: `≤ ${this.amountMax} €`,
        clear: remove(() => (this.amountMax = null)),
      });
    }
    if (this.accountFilterId !== null) {
      const account = this.accounts.find((a) => a.id === this.accountFilterId);
      chips.push({
        label: account ? 'excel_import.account_filter' : 'labels.account',
        params: { name: account?.name },
        clear: remove(() => (this.accountFilterId = null)),
      });
    }
    const term = this.searchTerm.trim();
    if (term) {
      chips.push({
        label: `"${term}"`,
        clear: remove(() => (this.searchTerm = '')),
      });
    }
    return chips;
  }

  private resetAdvancedFilters(): void {
    this.dateFrom = null;
    this.dateTo = null;
    this.amountMin = null;
    this.amountMax = null;
    this.typeFilter = 'all';
    this.accountFilterId = null;
  }

  clearAllFilters(): void {
    this.clearSearch();
    this.stateFilter = 'all';
    this.resetAdvancedFilters();
    this.updateDataSource();
  }

  // ── Bulk category ──

  applyBulkCategory(): void {
    if (!this.bulkCategoryId) {
      return;
    }
    const targets = this.transactions.filter(
      (t) =>
        t.selected &&
        t.ignore_in_analysis !== true &&
        t.transfer_direction == null &&
        (this.bulkType === 'expense' ? t.amount < 0 : t.amount >= 0)
    );
    for (const t of targets) {
      this.onCategoryChange(t, this.bulkCategoryId);
    }
    this.updateDataSource(targets);
  }

  // ── Row edits ──

  getCategories(t: ImportTransaction) {
    if (this.excelParser.inferTransactionType(t.amount) === 'expense') {
      return this.expenseCategories;
    }
    return this.incomeCategories;
  }

  onCategoryChange(transaction: ImportTransaction, categoryId: number) {
    transaction.suggestedCategoryId = categoryId;
    const category = this.getCategories(transaction).find(item => item.id === categoryId);
    transaction.suggestedCategoryName = category?.name ?? null;
    if (transaction.amount < 0 || !isDividendCategoryName(category?.name)) {
      transaction.investment_id = null;
    }
    this.suggestSourceForTransaction(transaction, categoryId);
  }

  private isDividendRow(transaction: ImportTransaction): boolean {
    if (transaction.amount < 0) {
      return false;
    }
    const category = this.incomeCategories.find(
      item => item.id === transaction.suggestedCategoryId,
    );
    return isDividendCategoryName(transaction.suggestedCategoryName ?? category?.name);
  }

  private investmentOptions(): Array<{ id: number; name: string }> {
    return this.investments.flatMap(investment => {
      if (investment.id == null) {
        return [];
      }
      const accountName = this.accountName(investment.account_id);
      return [{
        id: investment.id,
        name: accountName === '—'
          ? investment.description
          : `${investment.description} · ${accountName}`,
      }];
    });
  }

  private investmentName(value: number | null): string {
    if (value === null) return '—';
    const investment = this.investments.find(item => item.id === value);
    if (!investment) return '—';
    const accountName = this.accountName(investment.account_id);
    return accountName === '—'
      ? investment.description
      : `${investment.description} · ${accountName}`;
  }

  onAnalyzableChange(transaction: ImportTransaction, isAnalyzable: boolean): void {
    transaction.ignore_in_analysis = !isAnalyzable;
    transaction.selected = isAnalyzable &&
      transaction.transfer_direction == null &&
      transaction.transfer_counterparty_account_id == null;
    this.updateDataSource([transaction]);
  }

  // ── Selection ──

  updateDataSource(changedRows: readonly ImportTransaction[] = []): void {
    // Keep excluded and transfer rows out of the expense/income selection state.
    const rowsToRefresh = new Set(changedRows);
    this.transactions.forEach((t) => {
      if (
        t.transfer_direction != null ||
        t.transfer_counterparty_account_id != null
      ) {
        if (t.selected) {
          rowsToRefresh.add(t);
        }
        t.selected = false;
      } else if (t.ignore_in_analysis === true && t.selected === true) {
        rowsToRefresh.add(t);
        t.selected = false;
      }
    });
    const nextRows = this.filteredTransactions();
    const currentRows = this.dataSource.data;
    if (
      currentRows.length !== nextRows.length ||
      currentRows.some((row, index) => row !== nextRows[index])
    ) {
      this.dataSource.data = nextRows;
    }
    this.grid?.refreshRows([...rowsToRefresh]);
  }

  toggleAll(checked: boolean) {
    this.transactions.forEach((t) => {
      t.selected = t.ignore_in_analysis === true ||
        t.transfer_direction != null ||
        t.transfer_counterparty_account_id != null
        ? false
        : checked;
    });
    this.updateDataSource(this.transactions);
  }

  isAllSelected(): boolean {
    const selectable = this.transactions.filter(
      (t) => t.ignore_in_analysis !== true &&
        t.transfer_direction == null &&
        t.transfer_counterparty_account_id == null
    );
    return selectable.length > 0 && selectable.every((t) => t.selected);
  }

  isSomeSelected(): boolean {
    const selectable = this.transactions.filter(
      (t) => t.ignore_in_analysis !== true &&
        t.transfer_direction == null &&
        t.transfer_counterparty_account_id == null
    );
    const selectedCount = selectable.filter((t) => t.selected).length;
    return selectedCount > 0 && selectedCount < selectable.length;
  }

  // ── Source suggestion (merchant name heuristic, no HTTP) ──

  private suggestSourceForTransaction(transaction: ImportTransaction, categoryId: number) {
    if (!categoryId) {
      return;
    }
    if (transaction.source_id != null) {
      return;
    }
    const sourceByDescription = this.findSourceByDescription(transaction);
    if (sourceByDescription?.id) {
      transaction.source_id = sourceByDescription.id;
      return;
    }
    // Sin match por descripción: se deja null. El backend asigna el source
    // con sus source_rules al importar.
  }

  private findSourceByDescription(transaction: ImportTransaction): Source | null {
    const description = this.utilsService.normalize(String(transaction.description ?? ''));
    if (!description) return null;
    const expectedType: SourceEnum = transaction.amount < 0 ? SourceEnum.EXPENSE : SourceEnum.INCOME;
    const candidates = this.sources.filter((s) => s.type === expectedType);
    if (!candidates.length) return null;

    const sortedByNameLength = candidates.toSorted(
      (a, b) => (b.name?.length ?? 0) - (a.name?.length ?? 0)
    );

    return (
      sortedByNameLength.find((source) => {
        const sourceName = this.utilsService.normalize(String(source.name ?? ''));
        return !!sourceName && description.includes(sourceName);
      }) ?? null
    );
  }
}
