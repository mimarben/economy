import { TestBed } from '@angular/core/testing';
import {
  type GetRowIdParams,
  type ICellEditorParams,
  type ValueSetterParams,
} from 'ag-grid-community';
import { provideTranslateService } from '@ngx-translate/core';
import { CurrencyEnum } from '@app/core/const/Currency.enum';
import { SourceEnum } from '@app/core/const/Source.enum';
import { ImportTransaction } from '@import_models/import-transaction.model';
import { ImportPreviewComponent } from './import-preview.component';

describe('ImportPreviewComponent source selection', () => {
  let component: ImportPreviewComponent;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [ImportPreviewComponent],
      providers: [provideTranslateService()],
    });
    component = TestBed.createComponent(ImportPreviewComponent).componentInstance;
    component.sources = [{ id: 1, name: 'AQUAVALL', type: SourceEnum.EXPENSE }];
  });

  it('preserves the assigned source when the category changes', () => {
    const transaction: ImportTransaction = {
      date: '2026-01-01', description: 'AQUAVALL', amount: -10, selected: true,
      source_id: 2,
    };

    component.onCategoryChange(transaction, 5);

    expect(transaction.source_id).toBe(2);
  });

  it('suggests a source by name when none has been assigned', () => {
    const transaction: ImportTransaction = {
      date: '2026-01-01', description: 'AQUAVALL', amount: -10, selected: true,
      source_id: null,
    };

    component.onCategoryChange(transaction, 5);

    expect(transaction.source_id).toBe(1);
  });

  it('uses a manual source change as the canonical source value', () => {
    const transaction: ImportTransaction = {
      date: '2026-01-01', description: 'AQUAVALL', amount: -10, selected: true,
      source_id: 2,
    };
    const sourceColumn = component.columnDefs.find(def => def.colId === 'source');
    const setter = sourceColumn?.valueSetter;

    expect(typeof setter).toBe('function');
    if (typeof setter !== 'function') return;

    setter({
      data: transaction,
      newValue: 1,
    } as ValueSetterParams<ImportTransaction>);

    expect(transaction.source_id).toBe(1);
  });
});

describe('ImportPreviewComponent grid editors', () => {
  let component: ImportPreviewComponent;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [ImportPreviewComponent],
      providers: [provideTranslateService()],
    });
    component = TestBed.createComponent(ImportPreviewComponent).componentInstance;
  });

  it('enables one-click editing for searchable select columns', () => {
    const editableColumns = ['type', 'source', 'user', 'account', 'transfer', 'category'];
    const transaction: ImportTransaction = {
      date: '2026-01-01',
      description: 'Expense',
      amount: -10,
      selected: true,
    };

    for (const colId of editableColumns) {
      const column = component.columnDefs.find(def => def.colId === colId);
      const editable = typeof column?.editable === 'function'
        ? column.editable({ data: transaction } as ICellEditorParams<ImportTransaction>)
        : column?.editable;
      expect(editable).toBeTrue();
      expect(column?.cellEditor).toBeDefined();
      expect(column?.cellClass).toBe('editable-select-cell');
    }
  });

  it('limits category and source fields to the selected movement type', () => {
    const transaction: ImportTransaction = {
      date: '2026-01-01',
      description: 'Movement',
      amount: -10,
      selected: true,
    };
    component.expenseCategories = [{ id: 1, name: 'Expense category' }];
    component.incomeCategories = [{ id: 2, name: 'Income category' }];
    component.sources = [
      { id: 3, name: 'Expense source', type: SourceEnum.EXPENSE },
      { id: 4, name: 'Income source', type: SourceEnum.INCOME },
    ];
    expect(component.sources.map(source => String(source.type))).toEqual(['expense', 'income']);
    const categoryColumn = component.columnDefs.find(def => def.colId === 'category');
    const sourceColumn = component.columnDefs.find(def => def.colId === 'source');
    const editorParams = sourceColumn?.cellEditorParams;

    expect(component.getCategories(transaction)).toEqual(component.expenseCategories);
    expect(typeof editorParams).toBe('function');
    if (typeof editorParams !== 'function') return;
    expect(editorParams({ data: transaction } as ICellEditorParams<ImportTransaction>).options)
      .toEqual([component.sources[0]]);

    transaction.amount = 10;
    expect(component.getCategories(transaction)).toEqual(component.incomeCategories);
    expect(editorParams({ data: transaction } as ICellEditorParams<ImportTransaction>).options)
      .toEqual([component.sources[1]]);

    transaction.transfer_direction = 'out';
    expect(categoryColumn?.editable).toEqual(jasmine.any(Function));
    if (typeof categoryColumn?.editable === 'function') {
      expect(categoryColumn.editable({
        data: transaction,
      } as ICellEditorParams<ImportTransaction>)).toBeFalse();
    }
    if (typeof sourceColumn?.editable === 'function') {
      expect(sourceColumn.editable({
        data: transaction,
      } as ICellEditorParams<ImportTransaction>)).toBeFalse();
    }
  });

  it('places source immediately after category', () => {
    const columnOrder = component.columnDefs.map(def => def.colId);

    expect(columnOrder.indexOf('source')).toBe(columnOrder.indexOf('category') + 1);
  });

  it('allows changing a transaction type and updates the amount sign', () => {
    const transaction: ImportTransaction = {
      date: '2026-01-01',
      description: 'Card purchase',
      amount: -10,
      selected: true,
      card_id: 4,
      source_id: 9,
      suggestedCategoryId: 3,
      suggestedCategoryName: 'Compras',
    };
    const typeColumn = component.columnDefs.find(def => def.colId === 'type');

    expect(typeColumn?.editable).toBeTrue();
    const setter = typeColumn?.valueSetter;
    expect(typeof setter).toBe('function');
    if (typeof setter !== 'function') return;

    setter({
      data: transaction,
      newValue: 'income',
    } as ValueSetterParams<ImportTransaction>);

    expect(transaction.amount).toBe(10);
    expect(transaction.card_id).toBeNull();
    expect(transaction.source_id).toBeNull();
    expect(transaction.suggestedCategoryId).toBeNull();
    expect(transaction.suggestedCategoryName).toBeNull();
  });

  it('switches directly between transfer, income and expense without stale type fields', () => {
    const transaction: ImportTransaction = {
      date: '2026-01-01',
      description: 'Card purchase',
      amount: -10,
      selected: true,
      account_id: 3,
      card_id: 4,
      source_id: 5,
      suggestedCategoryId: 6,
      suggestedCategoryName: 'Compras',
      investment_id: 7,
      transfer_counterparty_account_id: 8,
    };
    component.sources = [{ id: 5, name: 'Store', type: SourceEnum.EXPENSE }];
    const typeSetter = component.columnDefs.find(def => def.colId === 'type')?.valueSetter;
    expect(typeof typeSetter).toBe('function');
    if (typeof typeSetter !== 'function') return;

    typeSetter({ data: transaction, newValue: 'transfer' } as ValueSetterParams<ImportTransaction>);
    expect(transaction).toEqual(jasmine.objectContaining({
      amount: -10,
      account_id: 3,
      transfer_direction: 'out',
      transfer_counterparty_account_id: null,
      source_id: null,
      card_id: null,
      suggestedCategoryId: null,
      suggestedCategoryName: null,
      investment_id: null,
      selected: false,
    }));

    typeSetter({ data: transaction, newValue: 'income' } as ValueSetterParams<ImportTransaction>);
    expect(transaction.amount).toBe(10);
    expect(transaction.transfer_direction).toBeNull();
    expect(transaction.transfer_counterparty_account_id).toBeNull();
    expect(transaction.selected).toBeTrue();

    typeSetter({ data: transaction, newValue: 'expense' } as ValueSetterParams<ImportTransaction>);
    expect(transaction.amount).toBe(-10);
    expect(transaction.transfer_direction).toBeNull();
    expect(transaction.selected).toBeTrue();
    expect(transaction.suggestedCategoryId).toBeNull();
  });

  it('keeps a discarded row excluded when its type changes', () => {
    const transaction: ImportTransaction = {
      date: '2026-01-01',
      description: 'Discarded',
      amount: -10,
      selected: false,
      ignore_in_analysis: true,
    };
    const typeSetter = component.columnDefs.find(def => def.colId === 'type')?.valueSetter;

    expect(typeof typeSetter).toBe('function');
    if (typeof typeSetter !== 'function') return;

    typeSetter({ data: transaction, newValue: 'transfer' } as ValueSetterParams<ImportTransaction>);

    expect(transaction.ignore_in_analysis).toBeTrue();
    expect(transaction.selected).toBeFalse();
  });

  it('marks a manually selected transfer and requires its destination separately', () => {
    const transaction: ImportTransaction = {
      date: '2026-01-01',
      description: 'Card purchase',
      amount: -10,
      selected: true,
      suggestedCategoryId: 3,
      transfer_counterparty_account_id: 8,
    };
    const setter = component.columnDefs.find(def => def.colId === 'type')?.valueSetter;

    expect(typeof setter).toBe('function');
    if (typeof setter !== 'function') return;

    setter({
      data: transaction,
      newValue: 'transfer',
    } as ValueSetterParams<ImportTransaction>);

    expect(transaction.transfer_direction).toBe('out');
    expect(transaction.transfer_counterparty_account_id).toBeNull();
    expect(transaction.selected).toBeFalse();
    expect(transaction.suggestedCategoryId).toBeNull();
  });

  it('shows an investment product selector for dividends regardless of account match', () => {
    const dividendRow: ImportTransaction = {
      date: '2026-01-01',
      description: 'Dividend payout',
      amount: 1.25,
      selected: true,
      suggestedCategoryId: 7,
    };
    component.incomeCategories = [{ id: 7, name: 'Dividendos (inversión)' }];
    component.investments = [{
      id: 9,
      description: 'Fondo monetario',
      account_id: 99,
      category_id: 1,
      currency: CurrencyEnum.EUR,
    }];
    component.transactions = [dividendRow];

    expect(component.columnDefs.find(def => def.colId === 'interestTarget')).toBeUndefined();

    const productColumn = component.columnDefs.find(def => def.colId === 'interestInvestment');
    expect(productColumn?.editable)
      .toEqual(jasmine.any(Function));

    const makeEditorParams = productColumn?.cellEditorParams;
    expect(typeof makeEditorParams).toBe('function');
    if (typeof makeEditorParams !== 'function') return;
    const editorParams = makeEditorParams({
      data: dividendRow,
    } as ICellEditorParams<ImportTransaction>);
    expect(editorParams.options).toEqual([
      { id: 9, name: 'Fondo monetario' },
    ]);

    component.onCategoryChange(dividendRow, 7);
    expect(dividendRow.investment_id).toBeUndefined();
  });

  it('does not require an investment product for account interest', () => {
    const accountInterestRow: ImportTransaction = {
      date: '2026-01-01',
      description: 'Interest payout',
      amount: 1.25,
      selected: true,
      suggestedCategoryId: 7,
      suggestedCategoryName: 'Dividendos (inversión)',
      investment_id: 9,
    };
    component.incomeCategories = [
      { id: 7, name: 'Dividendos (inversión)' },
      { id: 8, name: 'Intereses (cuenta)' },
    ];

    component.onCategoryChange(accountInterestRow, 8);

    const productColumn = component.columnDefs.find(def => def.colId === 'interestInvestment');
    expect(productColumn?.editable).toEqual(jasmine.any(Function));
    if (typeof productColumn?.editable === 'function') {
      expect(productColumn.editable({
        data: accountInterestRow,
      } as ICellEditorParams<ImportTransaction>)).toBeFalse();
    }
    expect(accountInterestRow.investment_id).toBeNull();
  });

  it('keeps rowData and row identity stable after a localized edit', () => {
    const transaction: ImportTransaction = {
      date: '2026-01-01', description: 'AQUAVALL', amount: -10, selected: true,
    };
    component.transactions = [transaction];
    component.updateDataSource();
    const previousRows = component.dataSource.data;
    const rowId = component.getRowId({ data: transaction } as GetRowIdParams<ImportTransaction>);

    transaction.suggestedCategoryId = 5;
    component.updateDataSource([transaction]);

    expect(component.dataSource.data).toBe(previousRows);
    expect(component.dataSource.data[0]).toBe(transaction);
    expect(component.getRowId({ data: transaction } as GetRowIdParams<ImportTransaction>)).toBe(rowId);
  });

  it('keeps discarded rows visible but out of uncategorized and mismatch validation', () => {
    const discarded: ImportTransaction = {
      date: 'not-a-date',
      description: 'Discarded',
      amount: Number.NaN,
      selected: false,
      ignore_in_analysis: true,
      balanceMismatch: true,
    };
    component.transactions = [discarded];

    component.updateDataSource();
    expect(component.dataSource.data).toEqual([discarded]);
    expect(component.nocatCount).toBe(0);
    expect(component.mismatchCount).toBe(0);
    expect(component.selectedCount).toBe(0);

    component.setStateFilter('nocat');
    expect(component.dataSource.data).toEqual([]);

    component.setStateFilter('ignored');
    expect(component.dataSource.data).toEqual([discarded]);
  });
});

describe('ImportPreviewComponent reversal review', () => {
  let component: ImportPreviewComponent;

  const transaction = (amount: number, overrides: Partial<ImportTransaction> = {}): ImportTransaction => ({
    date: '2026-09-27',
    description: amount < 0 ? 'E S  CARREFOUR PARQUESOL' : 'E S  CARREFOUR PARQUESOL Anulacion',
    amount,
    account_id: 1,
    card_id: 2,
    selected: true,
    ...overrides,
  });

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [ImportPreviewComponent],
      providers: [provideTranslateService()],
    });
    component = TestBed.createComponent(ImportPreviewComponent).componentInstance;
  });

  it('proposes matching holds and reversals without changing the selections or the real purchase', () => {
    const charge = transaction(-100);
    const reversal = transaction(100);
    const purchase = transaction(-53.62);
    component.transactions = [charge, purchase, reversal];

    expect(component.reversalPairs).toEqual([{ charge, reversal }]);
    expect(component.transactions.every((row) => row.selected && !row.ignore_in_analysis)).toBeTrue();

    component.setPairExcluded(component.reversalPairs[0], true);
    expect(charge.selected).toBeFalse();
    expect(reversal.selected).toBeFalse();
    expect(charge.ignore_in_analysis).toBeTrue();
    expect(reversal.ignore_in_analysis).toBeTrue();
    expect(purchase.selected).toBeTrue();

    component.setPairExcluded(component.reversalPairs[0], false);
    expect(charge.selected && reversal.selected).toBeTrue();
    expect(charge.ignore_in_analysis || reversal.ignore_in_analysis).toBeFalse();
  });

  it('does not propose ambiguous pairs, including a real purchase equal to the hold', () => {
    component.transactions = [transaction(-100), transaction(-100), transaction(100)];
    expect(component.reversalPairs).toEqual([]);
    component.transactions = [transaction(-100), transaction(100), transaction(100)];
    expect(component.reversalPairs).toEqual([]);
  });

  it('requires the same known account, card, date, exact amount and merchant', () => {
    const charge = transaction(-100);
    const mismatches: ImportTransaction[] = [
      transaction(100, { account_id: null }),
      transaction(100, { account_id: 2 }),
      transaction(100, { card_id: 3 }),
      transaction(100, { date: '2026-09-28' }),
      transaction(100.01),
      transaction(100.001),
      transaction(100, { description: 'OTRA GASOLINERA Anulacion' }),
    ];
    for (const mismatch of mismatches) {
      component.transactions = [charge, mismatch];
      expect(component.reversalPairs).toEqual([]);
    }
    component.transactions = [
      transaction(-100, { date: '2026-02-31' }),
      transaction(100, { date: '2026-02-31' }),
    ];
    expect(component.reversalPairs).toEqual([]);
  });

  it('recomputes suggestions if an account changes', () => {
    const charge = transaction(-130);
    const reversal = transaction(130);
    component.transactions = [charge, reversal];
    expect(component.reversalPairs.length).toBe(1);
    reversal.account_id = 3;
    expect(component.reversalPairs.length).toBe(0);
  });

  it('renders a review action that excludes and restores both rows', () => {
    const fixture = TestBed.createComponent(ImportPreviewComponent);
    const charge = transaction(-100);
    const reversal = transaction(100);
    fixture.componentRef.setInput('transactions', [charge, reversal]);
    fixture.detectChanges();

    const panel: HTMLElement = fixture.nativeElement.querySelector('.reversal-review');
    expect(panel.textContent).toContain('E S  CARREFOUR PARQUESOL');
    const button = panel.querySelector('button')!;
    button.click();
    fixture.detectChanges();
    expect(charge.selected || reversal.selected).toBeFalse();
    expect(panel.querySelector('button')).toBe(button);

    button.click();
    fixture.detectChanges();
    expect(charge.selected && reversal.selected).toBeTrue();
  });
});

describe('ImportPreviewComponent transfers', () => {
  let component: ImportPreviewComponent;

  const transaction = (amount: number, overrides: Partial<ImportTransaction> = {}): ImportTransaction => ({
    date: '2026-12-12',
    description: 'Traspaso entre cuentas',
    amount,
    account_id: amount < 0 ? 1 : 2,
    selected: true,
    ignore_in_analysis: true,
    ...overrides,
  });

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [ImportPreviewComponent],
      providers: [provideTranslateService()],
    });
    component = TestBed.createComponent(ImportPreviewComponent).componentInstance;
  });

  it('keeps mapped transfer rows out of expense selection without marking them ignored', () => {
    const outflow = transaction(-75);
    component.transactions = [outflow];

    component.setTransferForTransaction(outflow, 2);

    expect(outflow.transfer_direction).toBe('out');
    expect(outflow.selected).toBeFalse();
    expect(outflow.ignore_in_analysis).toBeFalse();

    component.toggleAll(true);
    expect(outflow.selected).toBeFalse();
    component.onAnalyzableChange(outflow, false);
    expect(outflow.ignore_in_analysis).toBeFalse();
  });

  it('allows discarding and restoring a transfer without clearing its discard state implicitly', () => {
    const transfer = transaction(-75, {
      transfer_direction: 'out',
      transfer_counterparty_account_id: 2,
      ignore_in_analysis: false,
    });
    component.transactions = [transfer];

    component.onAnalyzableChange(transfer, false);
    expect(transfer.ignore_in_analysis).toBeTrue();
    expect(transfer.selected).toBeFalse();
    component.updateDataSource();
    expect(transfer.ignore_in_analysis).toBeTrue();

    component.onAnalyzableChange(transfer, true);
    expect(transfer.ignore_in_analysis).toBeFalse();
    expect(transfer.selected).toBeFalse();
  });

  it('does not mark confirmed transfer pairs as ignored', () => {
    const outflow = transaction(-75);
    const inflow = transaction(75);
    component.transactions = [outflow, inflow];

    const pair = component.transferPairs[0];
    component.setTransferConfirmed(pair, true);

    expect(outflow.transfer_counterparty_account_id).toBe(2);
    expect(inflow.transfer_counterparty_account_id).toBe(1);
    expect(outflow.selected || inflow.selected).toBeFalse();
    expect(outflow.ignore_in_analysis || inflow.ignore_in_analysis).toBeFalse();
  });
});
