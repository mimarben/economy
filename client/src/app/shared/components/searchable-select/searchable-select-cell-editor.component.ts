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
      min-width: 16rem;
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
    this.value = params.value ?? null;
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
    this.value = value;
    if (!this.editorParams.multiple) {
      this.editorParams.stopEditing();
    }
  }

  afterGuiAttached(): void {
    this.searchableSelect()?.focus();
  }
}
