import { ChangeDetectionStrategy, Component, Inject } from '@angular/core';
import { A11yModule } from '@angular/cdk/a11y';
import { MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { TranslateModule } from '@ngx-translate/core';
import { SearchableSelectComponent } from '@shared/searchable-select/searchable-select.component';

export interface ConfirmDialogData {
  /** Clave i18n del título. */
  title: string;
  /** Clave i18n del mensaje. */
  message: string;
  /** Clave i18n del botón de confirmación. */
  confirmLabel?: string;
  /** Clave i18n del botón de cancelación. */
  cancelLabel?: string;
  /** Pinta el botón de confirmación como destructivo. */
  destructive?: boolean;
  replacementRequired?: boolean;
  replacementOptions?: Array<{ id: number; name: string }>;
}

@Component({
  selector: 'app-confirm-dialog',
  standalone: true,
  imports: [A11yModule, MatButtonModule, MatDialogModule, TranslateModule, SearchableSelectComponent],
  templateUrl: './confirm-dialog.component.html',
  styleUrl: './confirm-dialog.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ConfirmDialogComponent {
  selectedReplacementId: number | null = null;

  constructor(@Inject(MAT_DIALOG_DATA) readonly data: ConfirmDialogData) {}

  get confirmLabel(): string {
    return this.data.confirmLabel ?? 'common.delete';
  }

  get cancelLabel(): string {
    return this.data.cancelLabel ?? 'common.cancel';
  }

  setReplacementId(value: unknown): void {
    this.selectedReplacementId = typeof value === 'number' ? value : null;
  }
}
