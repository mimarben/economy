import { Component, Input, Output, EventEmitter, ViewChild, OnChanges, SimpleChanges } from '@angular/core';
import { MatTable, MatTableDataSource, MatTableModule } from '@angular/material/table';
import { MatPaginator, MatPaginatorModule } from '@angular/material/paginator';
import { MatSort, MatSortModule } from '@angular/material/sort';
import { TranslateModule } from '@ngx-translate/core';
import { CommonModule } from '@angular/common';

import { MATERIAL_IMPORTS } from '@app/utils/material.imports';

export interface TableColumn<T> {
  key: string;
  label: string;
  sortable?: boolean;
  formatter?: (value: any, row: T) => string;
  tooltipFormatter?: (value: any, row: T) => string;
}

@Component({
  selector: 'app-generic-table',
  standalone: true,
  imports: [
    CommonModule,
    ...MATERIAL_IMPORTS,
    TranslateModule,
    MatPaginatorModule,
    MatTableModule,
    MatSortModule,
  ],
  templateUrl: './generic-table.component.html',
  styleUrl: './generic-table.component.css',
})
export class GenericTableComponent<T> implements OnChanges {
  @Input() data: T[] = [];
  @Input() columns: TableColumn<T>[] = [];
  @Input() isLoading = false;
  @Input() errorMessage = '';
  @Input() filter = '';
  @Input() title = '';
  @Input() subtitle = '';
  @Input() addButtonLabel = '';
  @Input() noDataMessage = '';
  @Input() showDeleteAction = false;
  @Input() showDuplicateAction = false;
  @Input() showCompositionAction = false;
  @Input() showRefreshAction = true;
  @Input() scrollable = false;
  @Input() scrollHeight = '480px';
  @Input() tableClass = '';
  /**
   * Optional grouped rows. When set, every row with children gets an expand
   * button and the children are rendered below it in a nested table.
   */
  @Input() nestedRows: ((row: T) => T[]) | null = null;
  /** Stable identity used to keep groups expanded across data reloads. */
  @Input() rowId: ((row: T) => unknown) | null = null;
  /** Columns for the nested table; defaults to the parent columns. */
  @Input() nestedColumns: TableColumn<T>[] | null = null;
  /** Expand the first group as soon as it has children (dashboard behaviour). */
  @Input() autoExpandFirstGroup = false;
  /** Translation key used as the nested table caption. */
  @Input() nestedLabel = '';
  /**
   * Custom filter predicate.
   * When set, it overrides the default MatTableDataSource.filterPredicate.
   * (row: T, filter: string) => boolean
   */
  @Input() filterPredicate: ((row: T, filter: string) => boolean) | null = null;

  @Output() edit = new EventEmitter<T>();
  @Output() add = new EventEmitter<void>();
  @Output() delete = new EventEmitter<T>();
  @Output() duplicate = new EventEmitter<T>();
  @Output() composition = new EventEmitter<T>();
  @Output() refresh = new EventEmitter<void>();
  @Output() filterChanged = new EventEmitter<string>();

  dataSource = new MatTableDataSource<T>([]);
  private readonly expandedRows = new Set<unknown>();
  private autoExpanded = false;

  @ViewChild(MatPaginator)
  set paginator(paginator: MatPaginator | undefined) {
    this.dataSource.paginator = paginator ?? null;
  }

  @ViewChild(MatSort)
  set sort(sort: MatSort | undefined) {
    this.dataSource.sort = sort ?? null;
  }

  @ViewChild(MatTable) private table?: MatTable<T>;

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['filterPredicate'] && this.filterPredicate) {
      this.dataSource.filterPredicate = this.filterPredicate;
    }
    if (changes['data']) {
      this.dataSource.data = this.data;
      if (this.autoExpandFirstGroup && !this.autoExpanded) {
        const firstGroup = this.data.find(row => this.childrenOf(row).length > 0);
        if (firstGroup) {
          this.expandedRows.add(this.rowKey(firstGroup));
          this.autoExpanded = true;
        }
      }
    }

    if (changes['filter'] && this.filter !== undefined) {
      this.dataSource.filter = this.filter.trim().toLowerCase();
    }
  }

  applyFilter(event: Event): void {
    const filterValue = (event.target as HTMLInputElement).value.trim().toLowerCase();
    this.dataSource.filter = filterValue;
    this.filterChanged.emit(filterValue);
  }

  onEdit(row: T): void {
    this.edit.emit(row);
  }

  onDelete(row: T): void {
    this.delete.emit(row);
  }

  onDuplicate(row: T): void {
    this.duplicate.emit(row);
  }

  onComposition(row: T): void {
    this.composition.emit(row);
  }

  onAdd(): void {
    this.add.emit();
  }

  onRefresh(): void {
    this.refresh.emit();
  }

  childrenOf(row: T): T[] {
    return this.nestedRows ? this.nestedRows(row) : [];
  }

  cellValue(row: T, key: string): unknown {
    return (row as Record<string, unknown>)[key];
  }

  formattedCell(row: T, col: TableColumn<T>): string {
    const value = this.cellValue(row, col.key);
    return col.formatter ? col.formatter(value, row) : String(value ?? '');
  }

  tooltipCell(row: T, col: TableColumn<T>): string {
    return col.tooltipFormatter
      ? col.tooltipFormatter(this.cellValue(row, col.key), row)
      : '';
  }

  isExpanded(row: T): boolean {
    return this.expandedRows.has(this.rowKey(row));
  }

  toggleRow(row: T): void {
    const key = this.rowKey(row);
    if (this.expandedRows.has(key)) {
      this.expandedRows.delete(key);
    } else {
      this.expandedRows.add(key);
    }
    this.table?.renderRows();
  }

  isDetailRow = (_index: number, row: T): boolean =>
    this.isExpanded(row) && this.childrenOf(row).length > 0;

  get displayedColumns(): string[] {
    const columns = this.columns.map((col) => col.key as string);
    return this.nestedRows
      ? ['expand', ...columns, 'actions']
      : [...columns, 'actions'];
  }

  get detailColumns(): TableColumn<T>[] {
    return this.nestedColumns ?? this.columns;
  }

  private rowKey(row: T): unknown {
    return this.rowId ? this.rowId(row) : row;
  }
}
