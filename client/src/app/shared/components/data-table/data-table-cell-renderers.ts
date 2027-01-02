import { CommonModule, NgTemplateOutlet } from '@angular/common';
import { Component, TemplateRef } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import {
  ICellRendererAngularComp,
} from 'ag-grid-angular';
import {
  ICellRendererParams,
} from 'ag-grid-community';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { DataTableCellContext, DataTableColumn } from './data-table.types';

export interface DataTableTreeRowInfo {
  level: number;
  hasChildren: boolean;
  expanded: boolean;
}

export type DataTableCellRendererParams<T> = ICellRendererParams<T> & {
  dataColumn?: DataTableColumn<T>;
  cellTemplate?: TemplateRef<DataTableCellContext<T>> | null;
  translateService?: TranslateService;
  treeInfo?: (row: T) => DataTableTreeRowInfo | null;
  isTreeFirstColumn?: boolean;
  onTreeToggle?: (row: T) => void;
};

@Component({
  selector: 'app-data-table-cell-renderer',
  standalone: true,
  imports: [CommonModule, NgTemplateOutlet, TranslateModule, MatButtonModule, MatIconModule, MatTooltipModule],
  template: `
    @if (treeInfo(); as info) {
      <div [style.display]="'flex'" [style.align-items]="'center'"
        [style.padding-left.rem]="params.isTreeFirstColumn ? info.level * 1.25 : 0">
        @if (params.isTreeFirstColumn && info.hasChildren) {
          <button
            mat-icon-button
            type="button"
            [attr.aria-expanded]="info.expanded"
            [attr.aria-label]="(info.expanded ? 'common.collapse' : 'common.expand') | translate"
            [matTooltip]="(info.expanded ? 'common.collapse' : 'common.expand') | translate"
            (click)="toggleTree($event)"
          >
            <mat-icon aria-hidden="true">{{ info.expanded ? 'expand_more' : 'chevron_right' }}</mat-icon>
          </button>
        }
        <ng-container [ngTemplateOutlet]="content"></ng-container>
      </div>
    } @else {
      <ng-container [ngTemplateOutlet]="content"></ng-container>
    }

    <ng-template #content>
      @if (params.cellTemplate) {
        <ng-container
          *ngTemplateOutlet="params.cellTemplate; context: {
            $implicit: params.data,
            row: params.data,
            value: params.value,
            column: params.dataColumn
          }"
        ></ng-container>
      } @else if (params.value === true || params.value === false) {
        <span class="boolean-chip" [class.boolean-chip-true]="params.value" [class.boolean-chip-false]="!params.value">
          {{ (params.dataColumn?.formatter ? formattedValue() : (params.value ? 'labels.yes' : 'labels.no')) | translate }}
        </span>
      } @else if (isMixedTotal()) {
        <span class="mixed-total" [matTooltip]="'table.mixed_currency' | translate">—</span>
      } @else {
        {{ formattedValue() }}
      }
    </ng-template>
  `,
})
export class DataTableCellRendererComponent<T> implements ICellRendererAngularComp<T> {
  params!: DataTableCellRendererParams<T>;

  agInit(params: ICellRendererParams<T>): void {
    this.params = params as DataTableCellRendererParams<T>;
  }

  refresh(params: ICellRendererParams<T>): boolean {
    this.params = params as DataTableCellRendererParams<T>;
    return true;
  }

  treeInfo(): DataTableTreeRowInfo | null {
    const row = this.params.data;
    return row && this.params.treeInfo ? this.params.treeInfo(row) : null;
  }

  toggleTree(event: Event): void {
    event.stopPropagation();
    if (this.params.data) this.params.onTreeToggle?.(this.params.data);
  }

  formattedValue(): string {
    const column = this.params.dataColumn;
    const { data, value, node } = this.params;
    if (!column) {
      return String(value ?? '—');
    }
    if (node.rowPinned === 'bottom') {
      if (typeof value !== 'number') {
        return String(value ?? '');
      }
      const pinnedData = this.pinnedData();
      if (column.type === 'amount') {
        return new Intl.NumberFormat('es-ES', {
          style: 'currency',
          currency: this.currencyCode(pinnedData?.[`__currency_${column.field}`], column.currency),
          minimumFractionDigits: 2,
          maximumFractionDigits: Math.max(2, column.decimals ?? 2),
        }).format(value);
      }
      if (column.type === 'percentage') {
        return `${new Intl.NumberFormat('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)} %`;
      }
    }
    if (!data) {
      return String(value ?? '—');
    }
    if (column.formatter) {
      const formatted = column.formatter(value, data);
      if (formatted === '') {
        return '—';
      }
      return this.params.translateService?.instant(formatted) ?? formatted;
    }
    if (value === null || value === undefined || value === '') {
      return '—';
    }
    if (column.type === 'date') {
      const date = this.dateValue(value);
      return date === null
        ? '—'
        : `${String(date.getDate()).padStart(2, '0')}/${String(date.getMonth() + 1).padStart(2, '0')}/${date.getFullYear()}`;
    }
    if (column.type === 'amount' && typeof value === 'number') {
      return new Intl.NumberFormat('es-ES', {
        style: 'currency',
        currency: column.currencyField
          ? this.currencyCode(data[column.currencyField], column.currency)
          : this.currencyCode(column.currency),
        minimumFractionDigits: 2,
        maximumFractionDigits: Math.max(2, column.decimals ?? 2),
      }).format(value);
    }
    if (column.type === 'percentage' && typeof value === 'number') {
      return `${new Intl.NumberFormat('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)} %`;
    }
    return this.params.translateService?.instant(String(value)) ?? String(value);
  }

  isMixedTotal(): boolean {
    return this.params.node.rowPinned === 'bottom' &&
      this.pinnedData()?.[`__mixed_${this.params.dataColumn?.field ?? ''}`] === true;
  }

  private pinnedData(): Record<string, unknown> | null {
    const data: unknown = this.params.data;
    return typeof data === 'object' && data !== null
      ? data as Record<string, unknown>
      : null;
  }

  private currencyCode(value: unknown, fallback?: string): string {
    const candidate = typeof value === 'string' ? value.trim().toUpperCase() : '';
    const defaultCode = typeof fallback === 'string' ? fallback.trim().toUpperCase() : '';
    return candidate || defaultCode || 'EUR';
  }

  private dateValue(value: unknown): Date | null {
    if (value instanceof Date) {
      return Number.isNaN(value.getTime()) ? null : value;
    }
    if (typeof value !== 'string') {
      return null;
    }
    const dateOnly = /^(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?$/.exec(value);
    const date = dateOnly
      ? new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3]))
      : new Date(value);
    return Number.isNaN(date.getTime()) ? null : date;
  }
}

export type DataTableActionsRendererParams<T> = ICellRendererParams<T> & {
  showEdit?: boolean;
  showDelete?: boolean;
  showDuplicate?: boolean;
  onEdit?: (row: T) => void;
  onDelete?: (row: T) => void;
  onDuplicate?: (row: T) => void;
  translateService?: TranslateService;
  showActionsFor?: (row: T) => boolean;
};

@Component({
  selector: 'app-data-table-actions-renderer',
  standalone: true,
  imports: [MatButtonModule, MatIconModule, MatTooltipModule, TranslateModule],
  template: `
    @if (params.data && hasActions()) {
      @if (params.showEdit) {
        <button mat-icon-button type="button" [matTooltip]="'common.edit' | translate"
          [attr.aria-label]="'common.edit' | translate"
          (click)="$event.stopPropagation(); params.onEdit?.(params.data)">
          <mat-icon>edit</mat-icon>
        </button>
      }
      @if (params.showDuplicate) {
        <button mat-icon-button type="button" [matTooltip]="'common.duplicate' | translate"
          [attr.aria-label]="'common.duplicate' | translate"
          (click)="$event.stopPropagation(); params.onDuplicate?.(params.data)">
          <mat-icon>content_copy</mat-icon>
        </button>
      }
      @if (params.showDelete) {
        <button mat-icon-button type="button" class="delete-button" [matTooltip]="'common.delete' | translate"
          [attr.aria-label]="'common.delete' | translate"
          (click)="$event.stopPropagation(); params.onDelete?.(params.data)">
          <mat-icon>delete_outline</mat-icon>
        </button>
      }
    }
  `,
})
export class DataTableActionsRendererComponent<T> implements ICellRendererAngularComp<T> {
  params!: DataTableActionsRendererParams<T>;

  agInit(params: ICellRendererParams<T>): void {
    this.params = params as DataTableActionsRendererParams<T>;
  }

  refresh(params: ICellRendererParams<T>): boolean {
    this.params = params as DataTableActionsRendererParams<T>;
    return true;
  }

  hasActions(): boolean {
    return !!this.params.data && (this.params.showActionsFor?.(this.params.data) ?? true);
  }
}
