import { TranslateModule } from '@ngx-translate/core';
import { Component, ChangeDetectionStrategy, OnInit, signal, TemplateRef } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { MetaService } from '@core_services/meta.service';
import { Instrument } from '@investments_models/Instrument';
import { InvestmentCategoryBase as InvestmentCategory } from '@investments_models/InvestmentCategoryBase';
import { InstrumentService } from '@investments_services/instrument.service';
import { InvestmentCategoryService } from '@investments_services/investment-category.service';
import { MarketEnum } from '@app/core/const/Market.enum';

type InstrumentFormValue = Omit<Instrument, 'category_id'> & { category_id?: number | '' | null };

@Component({
  selector: 'app-instruments',
  imports: [DataTableComponent, MatButtonModule, MatDialogModule, TranslateModule],
  templateUrl: './instruments.component.html',
  styleUrl: './instruments.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class InstrumentsComponent implements OnInit {
  readonly instruments = signal<Instrument[]>([]);
  readonly errorMessage = signal('');
  readonly isLoading = signal(false);
  formFields: FormFieldConfig[] = [];
  readonly columns = signal<DataTableColumn<Instrument>[]>([]);

  constructor(
    private instrumentService: InstrumentService,
    private investmentCategoryService: InvestmentCategoryService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  loadInitialData(): void {
    this.isLoading.set(true);
    this.errorMessage.set('');
    forkJoin({
      instruments: this.instrumentService.getAll(),
      categories: this.investmentCategoryService.getAll(),
      meta: this.metaService.getMeta('instrument'),
    }).subscribe({
      next: ({ instruments, categories, meta }) => {
        this.instruments.set(instruments.response);

        const categoryMap = Object.fromEntries(
          categories.response.map((c: InvestmentCategory) => [c.id as number, c.name])
        );
        const relationOptions = {
          'investment-category': [
            { value: '', label: 'labels.none' },
            ...categories.response.map(
              (c: InvestmentCategory) => ({ value: c.id as number, label: c.name })
            ),
          ],
        };

        const currencyOptions = this.formFactory.getCurrencyOptions();
        const marketOptions = Object.values(MarketEnum).map(value => ({ value, label: value }));
        this.formFields = this.formFactory.enrichMetadataFields(
          meta.fields.filter((field: FormFieldConfig) => field.key !== 'instrument_type'),
          relationOptions,
        )
          .map(field => {
            if (field.key === 'is_active') return { ...field, defaultValue: true };
            if (field.key === 'currency') return { ...field, type: 'select', options: currencyOptions };
            if (field.key === 'asset_class') return { ...field, defaultValue: field.options?.[0]?.value ?? null };
            if (field.key === 'exchange' || field.key === 'quote_currency') {
              return {
                ...field,
                type: 'select',
                options: [
                  { value: '', label: 'labels.none' },
                  ...(field.key === 'exchange' ? marketOptions : currencyOptions),
                ],
              };
            }
            return field;
          });
        const baseCols = this.buildColumns(this.formFields);
        this.columns.set(baseCols.map((col) => {
          if (col.field === 'category_id') {
            return { ...col, formatter: (value: unknown) => value == null ? 'labels.none' : categoryMap[value as number] ?? String(value) };
          }
          return col;
        }));

        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_instruments');
        this.isLoading.set(false);
      },
    });
  }

  editInstrument(instrument: Instrument): void {
    this.openDialog(instrument);
  }

  addInstrument(): void {
    this.openDialog();
  }

  deleteInstrument(instrument: Instrument): void {
    const id = instrument.id;
    if (id == null) {
      this.toastService.error('api.INSTRUMENT_NOT_FOUND');
      return;
    }
    this.instrumentService.delete(id).subscribe({
      next: () => {
        this.instruments.set(this.instruments().filter(i => i.id !== id));
        this.toastService.success('api.INSTRUMENT_DELETED');
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  private openDialog(data?: Instrument): void {
    const id = data?.id;
    if (data && id == null) {
      this.toastService.error('api.INSTRUMENT_NOT_FOUND');
      return;
    }
    const dialogRef = this.dialog.open<GenericDialogComponent, unknown, InstrumentFormValue>(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_instrument' : 'dialogs.new_instrument',
        fields: this.formFields.map(field => {
          if (!data || !['currency', 'exchange', 'quote_currency'].includes(field.key)) return field;
          const value = data[field.key as 'currency' | 'exchange' | 'quote_currency'];
          if (!value || field.options?.some(option => option.value === value)) return field;
          return { ...field, options: [...(field.options ?? []), { value, label: value }] };
        }),
        initialData: data ?? {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (!result) return;
      const { category_id, exchange, quote_currency, ...fields } = result;
      this.saveInstrument({
        ...fields,
        category_id: category_id === '' ? null : category_id,
        exchange: exchange || null,
        quote_currency: quote_currency || null,
      }, id);
    });
  }

  private saveInstrument(instrument: Instrument, id?: number): void {
    const save = id == null ? this.instrumentService.create(instrument) : this.instrumentService.update(id, instrument);
    save.subscribe({
      next: (response: ApiResponse<Instrument>) => {
        this.instruments.set(id == null
          ? [response.response, ...this.instruments()]
          : this.instruments().map(item => item.id === id ? response.response : item));
        this.toastService.showToast(response, 'success');
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<Instrument>[] {
    return fields.map(field => ({
      field: field.key as Extract<keyof Instrument, string>,
      header: field.label,
      type: this.columnType(field),
      sortable: true,
    }));
  }

  private columnType(field: FormFieldConfig): DataTableColumn<Instrument>['type'] {
    if (field.type === 'date') return 'date';
    if (field.type === 'checkbox') return 'category';
    if (field.type === 'number') return 'text';
    if (field.type === 'select' && field.options?.length) return 'category';
    return 'text';
  }
}