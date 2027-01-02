import { Component, viewChild } from '@angular/core';
import { ICellEditorAngularComp } from 'ag-grid-angular';
import { ICellEditorParams } from 'ag-grid-community';
import { SearchableSelectComponent } from './searchable-select.component';

export type SearchableSelectEditorParams<T> = ICellEditorParams<T> & {
  options: readonly unknown[];
  bindLabel: string;
  bindValue: string;
  multiple?: boolean;
};

@Component({
  selector: 'app-searchable-select-cell-editor',
  standalone: true,
  imports: [SearchableSelectComponent],
  template: `
    <app-searchable-select
      #select
      [options]="editorParams.options"
      [bindLabel]="editorParams.bindLabel"
      [bindValue]="editorParams.bindValue"
      [multiple]="editorParams.multiple ?? false"
      [valor]="value"
      (valorChange)="onValueChange($event)"
    />
  `,
  styles: [`
    :host {
      display: block;
      box-sizing: border-box;
      width: min(20rem, calc(100vw - 1rem));
      min-width: min(16rem, calc(100vw - 1rem));
      max-width: calc(100vw - 1rem);
      padding: 0.35rem;
      border: 1px solid var(--app-border);
      border-radius: var(--radius-md);
      background: var(--bg-surface);
      box-shadow: var(--shadow-popover);
    }
  `],
})
export class SearchableSelectCellEditorComponent<T>
  implements ICellEditorAngularComp<T> {
  editorParams!: Pick<
    SearchableSelectEditorParams<T>,
    'options' | 'bindLabel' | 'bindValue' | 'multiple' | 'stopEditing'
  >;
  value: unknown | readonly unknown[] | null = null;
  private readonly searchableSelect = viewChild(SearchableSelectComponent);

  agInit(params: ICellEditorParams<T>): void {
    this.editorParams = params as SearchableSelectEditorParams<T>;
    this.value = this.boundValue(params.value ?? null);
  }

  getValue(): unknown | readonly unknown[] | null {
    return this.value;
  }

  isPopup(): boolean {
    return true;
  }

  getPopupPosition(): 'under' {
    return 'under';
  }

  onValueChange(value: unknown | readonly unknown[] | null): void {
    this.value = this.boundValue(value);
    if (!this.editorParams.multiple) {
      queueMicrotask(() => this.editorParams.stopEditing());
    }
  }

  afterGuiAttached(): void {
    this.searchableSelect()?.focus();
  }

  private boundValue(value: unknown): unknown {
    if (Array.isArray(value)) {
      return value.map(item => this.boundValue(item));
    }
    if (typeof value !== 'object' || value === null) {
      return value;
    }
    return Reflect.get(value, this.editorParams.bindValue) ?? null;
  }
}
