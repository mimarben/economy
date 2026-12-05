import { HarnessLoader } from '@angular/cdk/testing';
import { TestbedHarnessEnvironment } from '@angular/cdk/testing/testbed';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatButtonHarness } from '@angular/material/button/testing';
import { MATERIAL_ANIMATIONS, provideNativeDateAdapter } from '@angular/material/core';
import { MatDialogHarness } from '@angular/material/dialog/testing';
import { provideTranslateService, TranslateService } from '@ngx-translate/core';

import { DataTableComponent } from './data-table.component';
import { DataTableColumn } from './data-table.types';

interface TestRow {
  id: number;
  name: string;
  category: number;
  amount: number;
  date: string;
  currency: string;
  active?: boolean | null;
}

const ROWS: TestRow[] = [
  { id: 1, name: 'Café', category: 1, amount: 10.5, date: '2026-01-15', currency: 'EUR' },
  { id: 2, name: 'Libro', category: 2, amount: 20, date: '2026-02-20', currency: 'EUR' },
  { id: 3, name: 'Taxi', category: 1, amount: 5, date: '2026-03-05', currency: 'USD' },
];

const COLUMNS: DataTableColumn<TestRow>[] = [
  { field: 'name', header: 'fields.name', type: 'text' },
  {
    field: 'category',
    header: 'fields.category',
    type: 'category',
    filterOptions: [
      { value: 1, label: 'Food' },
      { value: 2, label: 'Books' },
    ],
  },
  {
    field: 'amount',
    header: 'fields.amount',
    type: 'amount',
    currencyField: 'currency',
    tone: 'negative',
  },
  { field: 'date', header: 'fields.date', type: 'date' },
];

function inputEvent(value: string): Event {
  const input = document.createElement('input');
  input.value = value;
  return { target: input } as unknown as Event;
}

describe(DataTableComponent.name, () => {
  let fixture: ComponentFixture<DataTableComponent<TestRow>>;
  let component: DataTableComponent<TestRow>;
  let root: HarnessLoader;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [DataTableComponent],
      providers: [
        provideTranslateService(),
        ...provideNativeDateAdapter(),
        { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
      ],
    });

    const translate = TestBed.inject(TranslateService);
    translate.setTranslation('en', {
      common: {
        search: 'Search',
        edit: 'Edit',
        delete: 'Delete',
        cancel: 'Cancel',
        actions: 'Actions',
        loading: 'Loading...',
        add: 'Add',
      },
      table: {
        no_data: 'No records found.',
        no_results: 'No records match the selected filters.',
        caption: 'Data table',
        region_label: 'Scrollable data table',
        filters: 'Filters',
        filters_hint: 'Filters are combined with the search box.',
        clear_filters: 'Clear filters',
        clear_search: 'Clear search',
        export_csv: 'Export CSV',
        results: '{{filtered}} of {{total}} records',
        records: '{{total}} records',
        total: 'Total',
        mixed_currency: 'Amounts in different currencies cannot be added together.',
        from: 'From',
        to: 'To',
        min: 'Min',
        max: 'Max',
        confirm_delete_title: 'Delete record',
        confirm_delete_message: 'Are you sure?',
      },
      labels: { yes: 'Yes', no: 'No', all: 'All' },
      fields: { name: 'Name', category: 'Category', amount: 'Amount', date: 'Date' },
    });
    translate.use('en');

    fixture = TestBed.createComponent<DataTableComponent<TestRow>>(DataTableComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('data', ROWS);
    fixture.componentRef.setInput('columns', COLUMNS);
    fixture.componentRef.setInput('defaultSort', { active: 'amount', direction: 'desc' });
    fixture.detectChanges();
    root = TestbedHarnessEnvironment.documentRootLoader(fixture);
  });

  it('applies the requested initial sort', () => {
    expect(component.dataSource.sort?.active).toBe('amount');
    expect(component.dataSource.sort?.direction).toBe('desc');
    expect(component.buildCsv().split('\r\n')[1]).toContain('"20,00"');
  });

  it('respects a custom maximum height when sizing the table', () => {
    fixture.componentRef.setInput('maxHeight', '150px');
    fixture.detectChanges();

    const scroll: HTMLElement = fixture.nativeElement.querySelector('.table-scroll');
    expect(scroll.getBoundingClientRect().height).toBeLessThanOrEqual(150);
    expect(getComputedStyle(scroll).maxHeight).toBe('150px');
  });

  it('fits the table and paginator within the available viewport height', () => {
    fixture.nativeElement.classList.add('fit-viewport');
    fixture.componentRef.setInput('title', 'Rules');
    fixture.componentRef.setInput('subtitle', 'Rule details');
    fixture.componentRef.setInput('data', Array.from({ length: 25 }, (_, index) => ({
      ...ROWS[0], id: index + 1,
    })));
    fixture.detectChanges();

    const host: HTMLElement = fixture.nativeElement;
    const card: HTMLElement = host.querySelector('.data-table-card')!;
    const scroll: HTMLElement = host.querySelector('.table-scroll')!;
    const paginator: HTMLElement = host.querySelector('mat-paginator')!;
    host.style.blockSize = '700px';
    expect(card.getBoundingClientRect().height).toBeCloseTo(700, 0);
    expect(card.getBoundingClientRect().bottom).toBeLessThanOrEqual(host.getBoundingClientRect().bottom + 1);
    expect(paginator.getBoundingClientRect().bottom).toBeLessThanOrEqual(card.getBoundingClientRect().bottom + 1);
    expect(scroll.scrollHeight).toBeGreaterThan(scroll.clientHeight);

    component.toggleFilters();
    fixture.detectChanges();
    expect(paginator.getBoundingClientRect().bottom).toBeLessThanOrEqual(card.getBoundingClientRect().bottom + 1);
    host.style.blockSize = '280px';
    expect(card.getBoundingClientRect().bottom).toBeLessThanOrEqual(host.getBoundingClientRect().bottom + 1);
    expect(paginator.getBoundingClientRect().bottom).toBeLessThanOrEqual(card.getBoundingClientRect().bottom + 1);
  });

  it('shows 20 rows per page by default', () => {
    fixture.componentRef.setInput('data', Array.from({ length: 22 }, (_, index) => ({
      ...ROWS[0], id: index + 1,
    })));
    fixture.detectChanges();

    expect(component.dataSource.paginator?.pageSize).toBe(20);
    expect(fixture.nativeElement.querySelectorAll('tr.mat-mdc-row').length).toBe(20);
  });

  it('shows boolean values as labelled chips without treating null as false', () => {
    fixture.componentRef.setInput('data', [
      { ...ROWS[0], active: true },
      { ...ROWS[1], active: false },
      { ...ROWS[2], active: null },
    ]);
    fixture.componentRef.setInput('columns', [
      { field: 'name', header: 'fields.name', type: 'text' },
      { field: 'active', header: 'fields.active', type: 'category' },
    ] satisfies DataTableColumn<TestRow>[]);
    fixture.detectChanges();

    const chips: HTMLElement[] = Array.from(fixture.nativeElement.querySelectorAll('.boolean-chip'));
    expect(chips.length).toBe(2);
    expect(chips.find(chip => chip.classList.contains('boolean-chip-true'))?.textContent?.trim()).toBe('Yes');
    expect(chips.find(chip => chip.classList.contains('boolean-chip-false'))?.textContent?.trim()).toBe('No');
    const cells: HTMLElement[] = Array.from(fixture.nativeElement.querySelectorAll('td.mat-column-active'));
    expect(cells.some(cell => cell.textContent?.trim() === '—')).toBeTrue();
  });

  it('combines the global search with per-column filters and clears them', () => {
    component.onSearchInput(inputEvent('cafe'));
    expect(component.filteredCount()).toBe(1);

    component.clearSearch();
    expect(component.filteredCount()).toBe(3);

    component.onCategoryFilterChange('category', [1]);
    expect(component.filteredCount()).toBe(2);

    component.onNumberFilterInput('amount', 'min', inputEvent('6'));
    expect(component.filteredCount()).toBe(1);

    component.onDateFilterChange('date', 'from', new Date(2026, 0, 1));
    component.onDateFilterChange('date', 'to', new Date(2026, 2, 31));
    expect(component.filteredCount()).toBe(1);

    component.clearFilters();
    expect(component.filteredCount()).toBe(3);
    expect(component.filterState()).toEqual({});
    expect(component.searchTerm()).toBe('');
  });

  it('renders an amount with the decimals the column asks for', () => {
    const firstCell = () => (fixture.nativeElement.querySelector('tbody td') as HTMLElement).textContent!.trim();

    fixture.componentRef.setInput('data', [{ ...ROWS[0], amount: 1320.408 }]);
    fixture.componentRef.setInput('columns', [{ field: 'amount', header: 'fields.amount', type: 'amount' }]);
    fixture.detectChanges();
    expect(firstCell()).toBe('€1,320.41');

    fixture.componentRef.setInput('columns', [{ field: 'amount', header: 'fields.amount', type: 'amount', decimals: 3 }]);
    fixture.detectChanges();
    expect(firstCell()).toBe('€1,320.408');
  });

  it('calculates footer totals over filtered rows and detects mixed currencies', () => {
    const amount = COLUMNS[2];
    component.onDateFilterChange('date', 'from', new Date(2026, 0, 1));
    component.onDateFilterChange('date', 'to', new Date(2026, 1, 28));

    expect(component.filteredCount()).toBe(2);
    expect(component.footerTotal(amount)).toBeCloseTo(30.5);
    expect(component.footerMixed(amount)).toBeFalse();

    component.onDateFilterChange('date', 'to', new Date(2026, 2, 31));
    expect(component.filteredCount()).toBe(3);
    expect(component.footerMixed(amount)).toBeTrue();

    component.clearFilters();
    component.onCategoryFilterChange('category', [2]);
    expect(component.footerTotal(amount)).toBe(20);
    expect(component.footerMixed(amount)).toBeFalse();
  });

  it('builds a filtered, sorted CSV with BOM, semicolons and Spanish formatting', () => {
    component.onCategoryFilterChange('category', [1]);
    const csv = component.buildCsv();
    const lines = csv.slice(1).split('\r\n');

    expect(csv.startsWith('\uFEFF')).toBeTrue();
    expect(lines[0]).toBe('"Name";"Category";"Amount";"Date"');
    expect(lines[1]).toContain('"Café"');
    expect(lines[1]).toContain('"10,50"');
    expect(lines[1]).toContain('"15/01/2026"');
    expect(lines[2]).toContain('"Taxi"');
    expect(lines.length).toBe(3);
  });

  it('emits delete only after confirmation', async () => {
    const deleted: TestRow[] = [];
    component.delete.subscribe((row) => deleted.push(row));

    const deleteButton = await root.getHarness(
      MatButtonHarness.with({ selector: 'button[aria-label="Delete"]' }),
    );
    await deleteButton.click();
    let dialog = await root.getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'Cancel' }))).click();
    await fixture.whenStable();
    expect(deleted).toEqual([]);

    await deleteButton.click();
    dialog = await root.getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'Delete' }))).click();
    await fixture.whenStable();
    expect(deleted).toEqual([ROWS[1]]);
  });
});
