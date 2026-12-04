import { Component, Inject, computed, inject, signal } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';

import { Instrument } from '@investments_models/Instrument';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';

export interface InvestmentInstrumentDialogData {
  title: string;
  action: string;
  instruments: Instrument[];
  selectedInstrumentId?: number | null;
}

@Component({
  selector: 'app-investment-instrument-dialog',
  standalone: true,
  imports: [MatDialogModule, TranslateModule, ...MATERIAL_IMPORTS],
  template: `
    <h2 mat-dialog-title>{{ data.title | translate }}</h2>
    <mat-dialog-content class="dialog-content">
      <form id="instrument-picker-form" (submit)="save($event)">
        <mat-form-field appearance="outline" class="search-field">
          <mat-label>{{ 'investments_instrument.picker.search' | translate }}</mat-label>
          <mat-icon matPrefix>search</mat-icon>
          <input
            matInput
            type="search"
            [value]="query()"
            [placeholder]="'investments_instrument.picker.placeholder' | translate"
            (input)="updateQuery($event)"
            autofocus>
          @if (query()) {
            <button
              mat-icon-button
              matSuffix
              type="button"
              (click)="clearQuery()"
              [attr.aria-label]="'table.clear_search' | translate">
              <mat-icon>close</mat-icon>
            </button>
          }
        </mat-form-field>

        <p class="result-count" aria-live="polite" aria-atomic="true">
          {{ 'investments_instrument.picker.results' | translate:{ count: filteredInstruments().length } }}
        </p>

        <div class="table-container">
          <table class="instrument-table">
            <caption class="sr-only">{{ 'investments_instrument.picker.table_caption' | translate }}</caption>
            <thead>
              <tr>
                <th scope="col" class="selection-column">
                  {{ 'investments_instrument.picker.select' | translate }}
                </th>
                <th scope="col">{{ 'instruments.name' | translate }}</th>
                <th scope="col">{{ 'fields.isin' | translate }}</th>
                <th scope="col">{{ 'instruments.ticker' | translate }}</th>
                <th scope="col">{{ 'instruments.asset_class' | translate }}</th>
              </tr>
            </thead>
            <tbody>
              @for (instrument of filteredInstruments(); track instrument.id) {
                <tr [class.selected]="selectedInstrumentId() === instrument.id">
                  <td class="selection-column">
                    <input
                      type="radio"
                      name="instrument"
                      class="instrument-radio"
                      [id]="'instrument-' + instrument.id"
                      [checked]="selectedInstrumentId() === instrument.id"
                      [attr.aria-label]="'investments_instrument.picker.select_name' | translate:{ name: instrument.name }"
                      (change)="select(instrument.id!)">
                  </td>
                  <td>
                    <label [for]="'instrument-' + instrument.id">{{ instrument.name }}</label>
                  </td>
                  <td class="identifier">{{ instrument.isin || '—' }}</td>
                  <td class="identifier">{{ instrument.ticker || '—' }}</td>
                  <td>{{ 'enum.asset_class.' + instrument.asset_class | translate }}</td>
                </tr>
              }
            </tbody>
          </table>
          @if (!filteredInstruments().length) {
            <div class="empty-state">
              <mat-icon>search_off</mat-icon>
              <p>{{ 'investments_instrument.picker.no_results' | translate }}</p>
            </div>
          }
        </div>
      </form>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" (click)="close()">{{ 'common.cancel' | translate }}</button>
      <button
        mat-flat-button
        color="primary"
        type="submit"
        form="instrument-picker-form"
        [disabled]="selectedInstrumentId() == null">
        {{ data.action | translate }}
      </button>
    </mat-dialog-actions>
  `,
  styles: `
    .dialog-content { width: min(46rem, calc(100vw - 3rem)); padding-top: .5rem; }
    .search-field { width: 100%; }
    .result-count { margin: -.25rem 0 .75rem; font-size: .8rem; color: var(--mat-sys-on-surface-variant); }
    .table-container { max-height: min(50vh, 28rem); overflow: auto; border: 1px solid var(--mat-sys-outline-variant); border-radius: .75rem; }
    .instrument-table { width: 100%; min-width: 40rem; border-collapse: collapse; font-size: .875rem; }
    th, td { padding: .75rem; text-align: start; border-bottom: 1px solid var(--mat-sys-outline-variant); }
    th { position: sticky; top: 0; z-index: 1; background: var(--mat-sys-surface-container-low); color: var(--mat-sys-on-surface-variant); font-size: .75rem; font-weight: 600; }
    tbody tr:last-child td { border-bottom: 0; }
    tbody tr:hover, tbody tr.selected { background: color-mix(in srgb, var(--mat-sys-primary) 8%, transparent); }
    .selection-column { width: 4rem; text-align: center; }
    .instrument-radio { width: 1.125rem; height: 1.125rem; accent-color: var(--mat-sys-primary); cursor: pointer; }
    label { cursor: pointer; }
    .identifier { font-variant-numeric: tabular-nums; }
    .empty-state { display: grid; place-items: center; gap: .5rem; padding: 2.5rem 1rem; color: var(--mat-sys-on-surface-variant); text-align: center; }
    .empty-state mat-icon { font-size: 2rem; width: 2rem; height: 2rem; }
    .empty-state p { margin: 0; }
    .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0; }
    @media (max-width: 600px) {
      .dialog-content { width: calc(100vw - 2rem); }
    }
  `,
})
export class InvestmentInstrumentDialogComponent {
  private readonly dialogRef = inject<MatDialogRef<InvestmentInstrumentDialogComponent>>(MatDialogRef);

  readonly query = signal('');
  readonly selectedInstrumentId = signal<number | null>(null);
  readonly filteredInstruments = computed(() => {
    const query = this.query().trim().toLocaleLowerCase();
    if (!query) {
      return this.data.instruments;
    }
    return this.data.instruments.filter(instrument =>
      instrument.name.toLocaleLowerCase().includes(query)
      || (instrument.isin ?? '').toLocaleLowerCase().includes(query),
    );
  });

  constructor(@Inject(MAT_DIALOG_DATA) public readonly data: InvestmentInstrumentDialogData) {
    this.selectedInstrumentId.set(data.selectedInstrumentId ?? null);
  }

  updateQuery(event: Event): void {
    this.query.set((event.target as HTMLInputElement).value);
  }

  clearQuery(): void {
    this.query.set('');
  }

  select(instrumentId: number): void {
    this.selectedInstrumentId.set(instrumentId);
  }

  save(event: Event): void {
    event.preventDefault();
    const instrumentId = this.selectedInstrumentId();
    if (instrumentId != null) {
      this.dialogRef.close({ instrument_id: instrumentId });
    }
  }

  close(): void {
    this.dialogRef.close();
  }
}
