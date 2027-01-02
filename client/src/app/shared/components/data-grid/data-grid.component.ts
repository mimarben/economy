import { CommonModule } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  effect,
  input,
  model,
  output,
  signal,
} from '@angular/core';
import type { Type } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { TranslateModule } from '@ngx-translate/core';
import { AgGridAngular } from 'ag-grid-angular';
import {
  ColDef,
  FilterChangedEvent,
  GetRowIdFunc,
  GridApi,
  GridReadyEvent,
  RowClickedEvent,
  RowClassRules,
  IRowNode,
  themeQuartz,
} from 'ag-grid-community';
import type { GetRowHeight, IsFullWidthRow } from 'ag-grid-community';
import { AG_GRID_LOCALE_ES_ES } from '@ag-grid-community/locale';

export interface DataGridSumColumn<T> {
  field: string;
  value: (row: T) => number;
  currency?: (row: T) => string;
}

@Component({
  selector: 'app-data-grid',
  standalone: true,
  imports: [
    CommonModule,
    AgGridAngular,
    TranslateModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
  ],
  templateUrl: './data-grid.component.html',
  styleUrl: './data-grid.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DataGridComponent<T> {
  readonly rowData = input<T[]>([]);
  readonly getRowId = input<GetRowIdFunc<T> | undefined>();
  readonly columnDefs = input<ColDef<T>[]>([]);
  readonly quickFilterText = model('');
  readonly rowClicked = output<T>();
  readonly filteredRowsChange = output<readonly T[]>();
  readonly sumColumns = input<readonly DataGridSumColumn<T>[]>([]);
  readonly totalLabelColumn = input('');
  readonly totalLabel = input('Total');
  readonly exportFilename = input('datos.csv');
  readonly showToolbar = input(true);
  readonly singleClickEdit = input(false);
  readonly height = input('560px');
  readonly defaultSort = input<{ field: string; direction: 'asc' | 'desc' } | null>(null);
  readonly rowClassRules = input<RowClassRules<T>>({});
  readonly fullWidthCellRenderer = input<Type<unknown>>();
  readonly fullWidthCellRendererParams = input<unknown>();
  readonly getRowHeight = input<GetRowHeight<T>>();
  readonly isFullWidthRow = input<IsFullWidthRow<T>>();

  readonly theme = themeQuartz;
  readonly localeText = AG_GRID_LOCALE_ES_ES;
  readonly defaultColDef: ColDef<T> = {
    sortable: true,
    filter: true,
    floatingFilter: true,
    resizable: true,
    minWidth: 100,
  };
  readonly pinnedBottomRowData = signal<Record<string, unknown>[]>([]);

  private readonly api = signal<GridApi<T> | null>(null);

  constructor() {
    effect(() => {
      const api = this.api();
      const filterText = this.quickFilterText();
      if (api) {
        api.setGridOption('quickFilterText', filterText);
        this.recalculateTotals();
        this.emitFilteredRows();
      }
    });

    effect(() => {
      this.rowData();
      this.sumColumns();
      this.totalLabelColumn();
      this.totalLabel();
      this.recalculateTotals();
    });

    effect(() => {
      const api = this.api();
      const sort = this.defaultSort();
      if (api && sort) {
        api.applyColumnState({
          state: [{ colId: sort.field, sort: sort.direction }],
          defaultState: { sort: null },
        });
      }
    });
  }

  onGridReady(event: GridReadyEvent<T>): void {
    this.api.set(event.api);
    this.recalculateTotals();
    this.emitFilteredRows();
  }

  refreshRows(rows: readonly T[]): void {
    const api = this.api();
    if (!api || rows.length === 0) {
      return;
    }

    const changedRows = new Set(rows);
    const rowNodes: IRowNode<T>[] = [];
    api.forEachNode(node => {
      if (node.data && changedRows.has(node.data)) {
        rowNodes.push(node);
      }
    });
    api.refreshCells({ rowNodes, force: true });
  }

  onFilterChanged(_event: FilterChangedEvent<T>): void {
    this.recalculateTotals();
    this.emitFilteredRows();
  }

  onModelUpdated(): void {
    this.emitFilteredRows();
  }

  onRowClicked(event: RowClickedEvent<T>): void {
    if (event.data) {
      this.rowClicked.emit(event.data);
    }
  }

  exportCsv(): void {
    this.api()?.exportDataAsCsv({ fileName: this.exportFilename() });
  }

  onSearchInput(event: Event): void {
    const target = event.target;
    if (target instanceof HTMLInputElement) {
      this.quickFilterText.set(target.value);
    }
  }

  private emitFilteredRows(): void {
    const rows: T[] = [];
    this.api()?.forEachNodeAfterFilterAndSort(node => {
      if (node.data) {
        rows.push(node.data);
      }
    });
    this.filteredRowsChange.emit(rows);
  }

  private recalculateTotals(): void {
    const api = this.api();
    const sumColumns = this.sumColumns();
    if (!sumColumns.length) {
      this.pinnedBottomRowData.set([]);
      return;
    }

    const totals: Record<string, unknown> = {};
    const currencies = new Map<string, Set<string>>();
    for (const column of sumColumns) {
      totals[column.field] = 0;
      currencies.set(column.field, new Set<string>());
    }

    if (api) {
      api.forEachNodeAfterFilter(node => {
        if (!node.data) {
          return;
        }
        for (const column of sumColumns) {
          const value = column.value(node.data);
          if (Number.isFinite(value)) {
            totals[column.field] = Number(totals[column.field]) + value;
            const currency = column.currency?.(node.data);
            if (currency) {
              currencies.get(column.field)?.add(currency);
            }
          }
        }
      });
    } else {
      for (const row of this.rowData()) {
        for (const column of sumColumns) {
          const value = column.value(row);
          if (Number.isFinite(value)) {
            totals[column.field] = Number(totals[column.field]) + value;
            const currency = column.currency?.(row);
            if (currency) {
              currencies.get(column.field)?.add(currency);
            }
          }
        }
      }
    }

    for (const column of sumColumns) {
      const availableCurrencies = [...(currencies.get(column.field) ?? [])];
      totals[`__mixed_${column.field}`] = availableCurrencies.length > 1;
      totals[`__currency_${column.field}`] = availableCurrencies[0] ?? '';
    }

    const labelColumn = this.totalLabelColumn();
    if (labelColumn) {
      totals[labelColumn] = this.totalLabel();
    }
    this.pinnedBottomRowData.set([totals]);
  }
}
