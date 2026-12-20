import { TestBed } from '@angular/core/testing';
import { provideTranslateService } from '@ngx-translate/core';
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
      source_id: 2, suggestedSourceId: 2,
    };

    component.onCategoryChange(transaction, 5);

    expect(transaction.source_id).toBe(2);
    expect(transaction.suggestedSourceId).toBe(2);
  });

  it('suggests a source by name when none has been assigned', () => {
    const transaction: ImportTransaction = {
      date: '2026-01-01', description: 'AQUAVALL', amount: -10, selected: true,
      source_id: null,
    };

    component.onCategoryChange(transaction, 5);

    expect(transaction.source_id).toBe(1);
    expect(transaction.suggestedSourceId).toBe(1);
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
    const editableColumns = ['source', 'user', 'account', 'transfer', 'category'];

    for (const colId of editableColumns) {
      const column = component.columnDefs.find(def => def.colId === colId);
      expect(column?.editable).toBeTrue();
      expect(column?.cellEditor).toBeDefined();
      expect(column?.cellClass).toBe('editable-select-cell');
    }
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

  it('does not mark confirmed transfer pairs as ignored', () => {
    const outflow = transaction(-75);
    const inflow = transaction(75);
    component.transactions = [outflow, inflow];

    const pair = component.transferPairs[0];
    component.setTransferConfirmed(pair, true);

    expect(outflow.transfer_account_id).toBe(2);
    expect(inflow.transfer_account_id).toBe(1);
    expect(outflow.selected || inflow.selected).toBeFalse();
    expect(outflow.ignore_in_analysis || inflow.ignore_in_analysis).toBeFalse();
  });
});
