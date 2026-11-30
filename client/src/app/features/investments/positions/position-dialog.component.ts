/**
 * New / edit position dialog.
 *
 * A position only says WHAT is held and WHERE: a name, the instrument, the
 * account, the category, the currency and the opening date. Money is added
 * later, movement by movement. The instrument can be created here so the
 * user does not have to leave the flow (with an optional market search that
 * fills in the name, ISIN and ticker).
 */
import { CommonModule } from '@angular/common';
import { Component, Inject, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';

import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { ToastService } from '@core_services/toast.service';
import { AccountBase } from '@finance_models/AccountBase';
import { InvestmentCategoryBase } from '@investments_models/InvestmentCategoryBase';
import { InvestmentBase } from '@investments_models/InvestmentBase';
import { Instrument, InstrumentOption } from '@investments_models/Instrument';
import { InstrumentSearchResult } from '@investments_models/MarketQuotes';
import { Position } from '@investments_models/Position';
import { AccountService } from '@finance_services/account.service';
import { InvestmentCategoryService } from '@investments_services/investment-category.service';
import { InstrumentService } from '@investments_services/instrument.service';
import { InvestmentService } from '@investments_services/investment.service';
import { MarketQuoteService } from '@investments_services/market-quote.service';
import { CurrencyEnum } from '@app/core/const/Currency.enum';
import { EXCHANGES, todayIso } from './position-format';

export interface PositionDialogData {
  /** Position to edit; undefined when creating */
  position?: Position;
  accounts: AccountBase[];
  categories: InvestmentCategoryBase[];
  instruments: Instrument[];
}

@Component({
  selector: 'app-position-dialog',
  standalone: true,
  imports: [
    CommonModule,
    ReactiveFormsModule,
    TranslateModule,
    MatDialogModule,
    ...MATERIAL_IMPORTS,
  ],
  template: `
    <h2 mat-dialog-title>
      {{ (data.position ? 'positions.edit' : 'positions.new') | translate }}
    </h2>
    <mat-dialog-content class="position-form">
      <form [formGroup]="form" (ngSubmit)="save()">
        <mat-form-field appearance="outline">
          <mat-label>{{ 'positions.field.name' | translate }}</mat-label>
          <input matInput formControlName="description" required
                 [placeholder]="'positions.field.name_placeholder' | translate">
        </mat-form-field>

        <div class="row">
          <mat-form-field appearance="outline">
            <mat-label>{{ 'positions.field.account' | translate }}</mat-label>
            <mat-select formControlName="account_id">
              @for (account of data.accounts; track account.id) {
                <mat-option [value]="account.id">{{ account.name }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
          <mat-form-field appearance="outline">
            <mat-label>{{ 'positions.field.category' | translate }}</mat-label>
            <mat-select formControlName="category_id">
              @for (category of data.categories; track category.id) {
                <mat-option [value]="category.id">{{ category.name }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
        </div>

        <div class="row">
          <mat-form-field appearance="outline">
            <mat-label>{{ 'positions.field.currency' | translate }}</mat-label>
            <mat-select formControlName="currency">
              @for (currency of currencies; track currency) {
                <mat-option [value]="currency">{{ currency }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
          <mat-form-field appearance="outline">
            <mat-label>{{ 'positions.field.open_date' | translate }}</mat-label>
            <input matInput type="date" formControlName="date">
          </mat-form-field>
        </div>

        <mat-form-field appearance="outline">
          <mat-label>{{ 'positions.field.instrument' | translate }}</mat-label>
          <mat-select formControlName="instrument_id">
            <mat-option [value]="null">{{ 'positions.field.no_instrument' | translate }}</mat-option>
            @for (instrument of instruments(); track instrument.id) {
              <mat-option [value]="instrument.id">
                {{ instrument.name }} · {{ 'enum.asset_class.' + instrument.asset_class | translate }}
              </mat-option>
            }
          </mat-select>
        </mat-form-field>
        <p class="hint">{{ 'positions.hint.instrument' | translate }}</p>

        <button mat-stroked-button type="button" class="toggle-create"
                (click)="createVisible.set(!createVisible())">
          <mat-icon>playlist_add</mat-icon>
          {{ 'positions.create_instrument' | translate }}
        </button>

        @if (createVisible()) {
          <div class="new-instrument">
            <div class="search-row">
              <mat-form-field appearance="outline" class="grow">
                <mat-label>{{ 'positions.search_in_market' | translate }}</mat-label>
                <input matInput [value]="searchQuery()" (input)="searchQuery.set($any($event.target).value)"
                       (keyup.enter)="search()">
              </mat-form-field>
              <button mat-stroked-button type="button" (click)="search()" [disabled]="searching()">
                <mat-icon>search</mat-icon>
                {{ 'common.search' | translate }}
              </button>
            </div>
            @if (results().length) {
              <div class="results">
                @for (result of results(); track result.isin ?? result.symbol ?? result.name) {
                  <button mat-button type="button" (click)="pick(result)">
                    {{ result.name }} · {{ result.isin }} @if (result.symbol) { · {{ result.symbol }} }
                  </button>
                }
              </div>
            }
            <form [formGroup]="instrumentForm" class="instrument-grid">
              <mat-form-field appearance="outline" class="span-2">
                <mat-label>{{ 'instruments.name' | translate }}</mat-label>
                <input matInput formControlName="name" required>
              </mat-form-field>
              <mat-form-field appearance="outline">
                <mat-label>{{ 'instruments.isin' | translate }}</mat-label>
                <input matInput formControlName="isin">
              </mat-form-field>
              <mat-form-field appearance="outline">
                <mat-label>{{ 'instruments.asset_class' | translate }}</mat-label>
                <mat-select formControlName="asset_class">
                  @for (assetClass of assetClasses; track assetClass) {
                    <mat-option [value]="assetClass">{{ 'enum.asset_class.' + assetClass | translate }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
              <mat-form-field appearance="outline">
                <mat-label>{{ 'instruments.currency' | translate }}</mat-label>
                <input matInput formControlName="currency" required>
              </mat-form-field>
              <mat-form-field appearance="outline">
                <mat-label>{{ 'instruments.ticker' | translate }}</mat-label>
                <input matInput formControlName="ticker">
              </mat-form-field>
              <mat-form-field appearance="outline">
                <mat-label>{{ 'instruments.exchange' | translate }}</mat-label>
                <mat-select formControlName="exchange">
                  <mat-option [value]="null">—</mat-option>
                  @for (market of markets; track market.code) {
                    <mat-option [value]="market.code">{{ market.label }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
              <mat-form-field appearance="outline">
                <mat-label>{{ 'instruments.quote_currency' | translate }}</mat-label>
                <input matInput formControlName="quote_currency">
              </mat-form-field>
              <div class="span-2 actions">
                <button mat-raised-button color="primary" type="button" (click)="createInstrument()"
                        [disabled]="saving() || instrumentForm.invalid">
                  {{ 'common.create' | translate }}
                </button>
              </div>
            </form>
          </div>
        }
      </form>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button (click)="close()">{{ 'common.cancel' | translate }}</button>
      <button mat-raised-button color="primary" (click)="save()" [disabled]="saving() || form.invalid">
        {{ 'common.save' | translate }}
      </button>
    </mat-dialog-actions>
  `,
  styles: `
    .position-form { display: grid; gap: 1rem; min-width: 22rem; padding-top: .5rem; }
    .position-form form { display: grid; gap: 1rem; }
    mat-form-field { width: 100%; }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
    .hint { margin: -.5rem 0 0; font-size: .8rem; color: var(--mat-sys-on-surface-variant); }
    .toggle-create { justify-self: start; }
    .new-instrument {
      display: grid; gap: 1rem; padding: 1rem;
      border: 1px solid var(--mat-sys-outline-variant); border-radius: .75rem;
    }
    .search-row { display: flex; gap: .5rem; align-items: center; }
    .search-row .grow { flex: 1; }
    .results { display: grid; gap: .25rem; max-height: 10rem; overflow: auto; }
    .results button { justify-content: start; text-align: left; }
    .instrument-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
    .span-2 { grid-column: 1 / -1; }
    .actions { display: flex; justify-content: flex-end; }
    @media (max-width: 560px) {
      .row, .instrument-grid { grid-template-columns: 1fr; }
    }
  `,
})
export class PositionDialogComponent {
  private readonly fb = inject(FormBuilder);
  private readonly toast = inject(ToastService);
  private readonly investmentService = inject(InvestmentService);
  private readonly instrumentService = inject(InstrumentService);
  private readonly marketQuoteService = inject(MarketQuoteService);
  private readonly dialogRef = inject<MatDialogRef<PositionDialogComponent, boolean>>(MatDialogRef);

  readonly currencies = Object.values(CurrencyEnum);
  readonly assetClasses = ['ETF', 'FUND', 'STOCK', 'CRYPTO', 'BOND', 'MANAGED_PORTFOLIO', 'OTHER'];
  readonly markets = EXCHANGES;

  instruments = signal<Instrument[]>([]);
  saving = signal(false);
  createVisible = signal(false);
  searching = signal(false);
  searchQuery = signal('');
  results = signal<InstrumentSearchResult[]>([]);

  /** Using `any` because the form controls are built in the constructor
   *  from injected data. Typed forms would need a separate type definition
   *  and still trigger Angular 21 strict-null checks on assignment. */
  form: any;
  instrumentForm: any;

  constructor(
    @Inject(MAT_DIALOG_DATA) public data: PositionDialogData,
  ) {
    this.instruments.set(this.data.instruments);

    this.form = this.fb.group({
      description: [this.data.position?.name ?? '', Validators.required],
      account_id: [this.data.position?.account_id ?? null, Validators.required],
      category_id: [this.data.position?.category_id ?? null, Validators.required],
      currency: [this.data.position?.currency ?? CurrencyEnum.EUR, Validators.required],
      date: [this.data.position?.open_date ?? todayIso(), Validators.required],
      instrument_id: [this.data.position?.instrument_id ?? null],
    });

    this.instrumentForm = this.fb.group({
      name: ['', Validators.required],
      isin: [''],
      asset_class: ['ETF', Validators.required],
      currency: ['EUR', Validators.required],
      ticker: [''],
      exchange: [null],
      quote_currency: [''],
    });
  }

  search(): void {
    const query = this.searchQuery().trim();
    if (!query) {
      return;
    }
    this.searching.set(true);
    this.marketQuoteService.searchInstruments(query).subscribe({
      next: response => this.results.set(response.response?.results ?? []),
      error: () => this.results.set([]),
      complete: () => this.searching.set(false),
    });
  }

  pick(result: InstrumentSearchResult): void {
    const exchange = (result.exchange ?? '').toUpperCase();
    this.instrumentForm.patchValue({
      name: result.name ?? this.instrumentForm.controls.name.value,
      isin: result.isin || '',
      ticker: result.symbol ?? '',
      quote_currency: result.currency ?? '',
      currency: result.currency || 'EUR',
      exchange: EXCHANGES.find(market => exchange.includes(market.code))?.code ?? null,
    } satisfies Partial<typeof this.instrumentForm.value>);
    this.results.set([]);
  }

  createInstrument(): void {
    if (this.instrumentForm.invalid) {
      return;
    }
    const value = this.instrumentForm.getRawValue();
    this.saving.set(true);
    this.instrumentService.create({
      name: value.name,
      isin: value.isin || null,
      asset_class: value.asset_class,
      currency: value.currency,
      ticker: value.ticker || null,
      exchange: value.exchange || null,
      quote_currency: value.quote_currency || null,
    } as Instrument).subscribe({
      next: response => {
        const created = response.response as unknown as Instrument;
        this.instruments.update(items => [...items, created]);
        this.form.controls.instrument_id.setValue(created.id ?? null);
        this.createVisible.set(false);
        this.saving.set(false);
        this.toast.success('positions.instrument_created');
      },
      error: (error: unknown) => this.fail(error),
    });
  }

  save(): void {
    if (this.form.invalid || this.saving()) {
      return;
    }
    const value = this.form.getRawValue();
    const payload: InvestmentBase = {
      description: String(value.description).trim(),
      date: value.date ?? todayIso(),
      currency: value.currency as CurrencyEnum,
      account_id: value.account_id as number,
      category_id: value.category_id as number,
      instrument_id: value.instrument_id ?? null,
    };
    this.saving.set(true);
    const request = this.data.position
      ? this.investmentService.update(this.data.position.investment_id, payload)
      : this.investmentService.create(payload);
    request.subscribe({
      next: () => this.dialogRef.close(true),
      error: (error: unknown) => this.fail(error),
    });
  }

  close(): void {
    this.dialogRef.close(false);
  }

  private fail(error: unknown): void {
    this.saving.set(false);
    this.toast.showError(error);
  }
}
