import { Component } from '@angular/core';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { ICellRendererAngularComp } from 'ag-grid-angular';
import { ICellRendererParams } from 'ag-grid-community';
import { ImportTransaction } from '@import_models/import-transaction.model';

type CheckboxRendererParams = ICellRendererParams<ImportTransaction> & {
  ariaLabel?: string;
  checked: (row: ImportTransaction) => boolean;
  disabled: (row: ImportTransaction) => boolean;
  onChange: (row: ImportTransaction, checked: boolean) => void;
};

@Component({
  selector: 'app-import-preview-checkbox-renderer',
  standalone: true,
  imports: [MatCheckboxModule],
  template: `
    @if (params.data; as row) {
      <mat-checkbox
        [checked]="params.checked(row)"
        [disabled]="params.disabled(row)"
        [attr.aria-label]="params.ariaLabel"
        (change)="params.onChange(row, $event.checked)"
      />
    }
  `,
})
export class ImportPreviewCheckboxRendererComponent
  implements ICellRendererAngularComp<ImportTransaction> {
  params!: CheckboxRendererParams;

  agInit(params: ICellRendererParams<ImportTransaction>): void {
    this.params = params as CheckboxRendererParams;
  }

  refresh(params: ICellRendererParams<ImportTransaction>): boolean {
    this.params = params as CheckboxRendererParams;
    return true;
  }
}
