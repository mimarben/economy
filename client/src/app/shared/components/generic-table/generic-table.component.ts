import { Component, Input, Output, EventEmitter, ViewChild, OnChanges, SimpleChanges } from '@angular/core';
import { MatTableDataSource, MatTableModule } from '@angular/material/table';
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

  @ViewChild(MatPaginator)
  set paginator(paginator: MatPaginator | undefined) {
    this.dataSource.paginator = paginator ?? null;
  }

  @ViewChild(MatSort)
  set sort(sort: MatSort | undefined) {
    this.dataSource.sort = sort ?? null;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['filterPredicate'] && this.filterPredicate) {
      this.dataSource.filterPredicate = this.filterPredicate;
    }
    if (changes['data']) {
      this.dataSource.data = this.data;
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

  get displayedColumns(): string[] {
    return [...this.columns.map((col) => col.key as string), 'actions'];
  }
}
