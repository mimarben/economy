import { ComponentFixture, TestBed } from '@angular/core/testing';
import { IRowNode } from 'ag-grid-community';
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

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [DataTableComponent],
      providers: [provideTranslateService()],
    });

    const translate = TestBed.inject(TranslateService);
    translate.setTranslation('en', {
      common: { search: 'Search', actions: 'Actions' },
      table: { total: 'Total' },
      fields: { name: 'Name', category: 'Category', amount: 'Amount', date: 'Date' },
    });
    translate.use('en');

    fixture = TestBed.createComponent<DataTableComponent<TestRow>>(DataTableComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('data', ROWS);
    fixture.componentRef.setInput('columns', COLUMNS);
    fixture.detectChanges();
  });

  it('uses the right Community filter for each column type', () => {
    const definitions = component.gridColumnDefs();
    expect(definitions.map(column => column.filter)).toEqual([
      'agTextColumnFilter',
      'agTextColumnFilter',
      'agNumberColumnFilter',
      'agDateColumnFilter',
    ]);
    expect(definitions.every(column => column.sortable)).toBeTrue();
  });

  it('keeps the flat table filters and includes a parent for a matching child in a tree', () => {
    const flatDefinitions = component.gridColumnDefs();
    expect(flatDefinitions.slice(0, COLUMNS.length).map(column => column.filter)).toEqual([
      'agTextColumnFilter',
      'agTextColumnFilter',
      'agNumberColumnFilter',
      'agDateColumnFilter',
    ]);

    const child: TestRow = { ...ROWS[1], id: 4, name: 'Libro hijo' };
    fixture.componentRef.setInput('tree', {
      getId: (row: TestRow) => row.id,
      getChildren: (row: TestRow) => row.id === 1 ? [child] : [],
    });
    fixture.detectChanges();

    expect(component.gridColumnDefs().every(column => column.filter === false && column.floatingFilter === false))
      .toBeTrue();
    expect(component.gridFilteredRows().map(row => row.name)).toEqual(['Café', 'Libro', 'Taxi']);

    component.onSearchInput(inputEvent('hijo'));
    expect(component.gridFilteredRows().map(row => row.name)).toEqual(['Café', 'Libro hijo']);
    expect((component.gridFilteredRows()[1] as unknown as { source: TestRow }).source).toBe(child);
  });

  it('keeps a full-width detail row immediately after its tree parent', () => {
    const detail: TestRow = { ...ROWS[0], id: 5, name: 'Instrument details' };
    fixture.componentRef.setInput('tree', {
      getId: (row: TestRow) => row.id,
      getChildren: (row: TestRow) => row.id === 1 ? [ROWS[1]] : [],
    });
    fixture.componentRef.setInput('detailRow', (row: TestRow) => row.id === 1 ? detail : null);
    fixture.detectChanges();

    expect(component.gridFilteredRows().map(row => row.name)).toEqual([
      'Café', 'Instrument details', 'Libro', 'Taxi',
    ]);
  });

  it('sorts text naturally in Spanish and numeric values by their raw values', () => {
    const definitions = component.gridColumnDefs();
    const textComparator = definitions[0].comparator;
    if (typeof textComparator !== 'function') {
      fail('Text columns should use a single comparator function.');
      return;
    }
    const first = { ...ROWS[0], name: 'Cuenta 2' };
    const second = { ...ROWS[1], name: 'Cuenta 10' };
    expect(textComparator('Cuenta 2', 'Cuenta 10', { data: first } as IRowNode<TestRow>, { data: second } as IRowNode<TestRow>, false))
      .toBeLessThan(0);

    const amountComparator = definitions[2].comparator;
    if (typeof amountComparator !== 'function') {
      fail('Numeric columns should use a single comparator function.');
      return;
    }
    expect(amountComparator(5, 20, { data: ROWS[2] } as IRowNode<TestRow>, { data: ROWS[1] } as IRowNode<TestRow>, false))
      .toBeLessThan(0);
  });

  it('defaults date columns to descending order', () => {
    expect(component.gridDefaultSort()).toEqual({ field: 'date', direction: 'desc' });
  });

  it('combines accent-insensitive search with the column filters', () => {
    component.onSearchInput(inputEvent('cafe'));
    expect(component.filteredCount()).toBe(1);

    component.clearSearch();
    component.onCategoryFilterChange('category', [1]);
    expect(component.filteredCount()).toBe(2);

    component.onNumberFilterInput('amount', 'min', inputEvent('6'));
    expect(component.filteredCount()).toBe(1);

    component.clearFilters();
    expect(component.filteredCount()).toBe(3);
    expect(component.filterState()).toEqual({});
    expect(component.searchTerm()).toBe('');
  });

  it('inserts an expanded detail row directly after its matching parent row', () => {
    const detail = { ...ROWS[0], name: 'Instrument details' };
    fixture.componentRef.setInput('detailRow', (row: TestRow) =>
      row.id === 1 ? detail : null,
    );

    expect(component.gridFilteredRows().map(row => row.name)).toEqual([
      'Café',
      'Instrument details',
      'Libro',
      'Taxi',
    ]);

    component.onCategoryFilterChange('category', [2]);
    expect(component.gridFilteredRows().map(row => row.name)).toEqual(['Libro']);
  });

  it('exports filtered rows with Spanish number and date formatting', () => {
    component.onCategoryFilterChange('category', [1]);
    const csv = component.buildCsv();
    const lines = csv.slice(1).split('\r\n');

    expect(csv.startsWith('\uFEFF')).toBeTrue();
    expect(lines[0]).toBe('"Name";"Category";"Amount";"Date"');
    expect(lines[1]).toContain('"Taxi"');
    expect(lines[1]).toContain('"5,00"');
    expect(lines[1]).toContain('"05/03/2026"');
    expect(lines[2]).toContain('"Café"');
    expect(lines.length).toBe(3);
  });
});
