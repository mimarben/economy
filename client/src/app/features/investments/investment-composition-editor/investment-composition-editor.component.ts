import { CommonModule } from '@angular/common';
import { Component, Inject, computed, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogConfig, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';
import { forkJoin } from 'rxjs';

import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { Instrument } from '@investments_models/Instrument';
import { CompositionUpsert, InvestmentComposition } from '@investments_models/InvestmentComposition';
import { InstrumentService } from '@investments_services/instrument.service';
import { InvestmentCompositionService } from '@investments_services/investment-composition.service';

interface CompositionRow {
  component_instrument_id: number | null;
  weight: number;
  note: string;
}

export interface InvestmentCompositionEditorData {
  instrumentId: number | null;
  investmentName: string;
}

/** Sizing shared by every place that opens the editor. */
export const COMPOSITION_EDITOR_DIALOG_CONFIG: MatDialogConfig = {
  width: 'min(56rem, calc(100dvw - 2rem))',
  // Angular Material caps every dialog at 560px unless maxWidth is set here.
  maxWidth: 'calc(100dvw - 2rem)',
  maxHeight: 'calc(100dvh - 2rem)',
};

@Component({
  selector: 'app-investment-composition-editor',
  standalone: true,
  imports: [CommonModule, FormsModule, TranslateModule, ...MATERIAL_IMPORTS],
  templateUrl: './investment-composition-editor.component.html',
  styleUrl: './investment-composition-editor.component.css',
})
export class InvestmentCompositionEditorComponent {
  instruments = signal<Instrument[]>([]);
  rows = signal<CompositionRow[]>([]);
  validFrom = signal(new Date().toISOString().slice(0, 10));
  allowIncomplete = signal(false);
  loading = signal(true);
  loadFailed = signal(false);
  saving = signal(false);
  createInstrumentVisible = signal(false);
  newInstrumentName = signal('');
  newInstrumentAssetClass = signal('FUND');
  newInstrumentCurrency = signal('EUR');
  newInstrumentIsin = signal('');

  totalWeight = computed(() =>
    this.rows().reduce((total, row) => total + (Number(row.weight) || 0), 0)
  );
  isComplete = computed(() => Math.abs(this.totalWeight() - 100) <= 0.01);
  canSave = computed(() =>
    this.rows().length > 0
    && this.rows().every(row => row.component_instrument_id !== null && row.weight > 0)
    && this.totalWeight() <= 100.01
    && (this.isComplete() || this.allowIncomplete())
  );
  hasDuplicateInstruments = computed(() => {
    const ids = this.rows()
      .map(row => row.component_instrument_id)
      .filter((id): id is number => id !== null);
    return new Set(ids).size !== ids.length;
  });

  constructor(
    @Inject(MAT_DIALOG_DATA) public data: InvestmentCompositionEditorData,
    private dialogRef: MatDialogRef<InvestmentCompositionEditorComponent>,
    private instrumentService: InstrumentService,
    private compositionService: InvestmentCompositionService,
    private toastService: ToastService,
  ) {
    const { instrumentId } = data;
    if (instrumentId === null) {
      this.loading.set(false);
      return;
    }

    forkJoin({
      instruments: this.instrumentService.getAll(),
      composition: this.compositionService.getCurrent(instrumentId),
    }).subscribe({
      next: ({ instruments, composition }) => {
        this.instruments.set(instruments.response.filter(instrument => instrument.id !== instrumentId));
        this.rows.set(composition.response.map(this.toRow));
        if (composition.response.length) {
          this.validFrom.set(composition.response[0].valid_from);
        }
        this.loading.set(false);
      },
      error: (error) => {
        this.loadFailed.set(true);
        this.loading.set(false);
        this.toastService.showError(error);
      },
    });
  }

  addRow(): void {
    const available = this.instruments().find(
      instrument => !this.rows().some(row => row.component_instrument_id === instrument.id)
    );
    this.rows.update(rows => [
      ...rows,
      {
        component_instrument_id: available?.id ?? null,
        weight: 0,
        note: '',
      },
    ]);
  }

  removeRow(index: number): void {
    this.rows.update(rows => rows.filter((_row, rowIndex) => rowIndex !== index));
  }

  updateInstrument(index: number, instrumentId: number): void {
    this.updateRow(index, { component_instrument_id: instrumentId });
  }

  updateWeight(index: number, value: number | string): void {
    this.updateRow(index, { weight: Number(value) || 0 });
  }

  updateNote(index: number, note: string): void {
    this.updateRow(index, { note });
  }

  instrumentName(instrumentId: number | null): string {
    return this.instruments().find(item => item.id === instrumentId)?.name
      ?? 'labels.pending';
  }

  save(): void {
    const { instrumentId } = this.data;
    if (instrumentId === null || this.loadFailed() || !this.canSave() || this.hasDuplicateInstruments()) return;
    const payload: CompositionUpsert = {
      items: this.rows().map(row => ({
        component_instrument_id: row.component_instrument_id as number,
        weight: row.weight,
        note: row.note || null,
      })),
      valid_from: this.validFrom(),
      allow_incomplete: this.allowIncomplete(),
    };
    this.saving.set(true);
    this.compositionService.replace(instrumentId, payload).subscribe({
      next: (response) => {
        this.toastService.showToast(response, environment.toastType.Success, {});
        this.dialogRef.close(true);
      },
      error: (error) => {
        this.saving.set(false);
        this.toastService.showError(error);
      },
    });
  }

  createInstrument(): void {
    const name = this.newInstrumentName().trim();
    if (!name) return;
    const isin = this.newInstrumentIsin().trim().toUpperCase() || null;
    this.saving.set(true);
    this.instrumentService.create({
      name,
      asset_class: this.newInstrumentAssetClass(),
      currency: this.newInstrumentCurrency(),
      category_id: null,
      is_active: true,
      isin,
    }).subscribe({
      next: (response) => {
        this.instruments.update(items => [...items, response.response]);
        this.rows.update(rows => [
          ...rows,
          {
            component_instrument_id: response.response.id ?? null,
            weight: 0,
            note: '',
          },
        ]);
        this.newInstrumentName.set('');
        this.newInstrumentIsin.set('');
        this.createInstrumentVisible.set(false);
        this.saving.set(false);
      },
      error: (error) => {
        this.saving.set(false);
        this.toastService.showError(error);
      },
    });
  }

  close(): void {
    this.dialogRef.close();
  }

  private toRow = (item: InvestmentComposition): CompositionRow => ({
    component_instrument_id: item.component_instrument_id,
    weight: Number(item.weight),
    note: item.note ?? '',
  });

  private updateRow(index: number, changes: Partial<CompositionRow>): void {
    this.rows.update(rows => rows.map((row, rowIndex) =>
      rowIndex === index ? { ...row, ...changes } : row
    ));
  }
}
