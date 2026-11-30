import { TranslateModule } from '@ngx-translate/core';
import { Component, ChangeDetectorRef, OnInit, TemplateRef } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { filter, forkJoin, switchMap } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { GenericTableComponent, TableColumn } from '@shared/generic-table/generic-table.component';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { MetaService } from '@core_services/meta.service';
import { Instrument } from '@investments_models/Instrument';
import { InvestmentCategoryBase as InvestmentCategory } from '@investments_models/InvestmentCategoryBase';
import { InstrumentService } from '@investments_services/instrument.service';
import { InvestmentCategoryService } from '@investments_services/investment-category.service';

type InstrumentFormValue = Omit<Instrument, 'category_id'> & { category_id?: number | '' | null };

@Component({
  selector: 'app-instruments',
  imports: [GenericTableComponent, MatButtonModule, MatDialogModule, TranslateModule],
  templateUrl: './instruments.component.html',
  styleUrl: './instruments.component.css'
})
export class InstrumentsComponent implements OnInit {
  instruments: Instrument[] = [];
  errorMessage = '';
  isLoading = false;
  formFields: FormFieldConfig[] = [];
  columns: TableColumn<Instrument>[] = [];

  constructor(
    private instrumentService: InstrumentService,
    private investmentCategoryService: InvestmentCategoryService,
    private cdr: ChangeDetectorRef,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  loadInitialData(): void {
    this.isLoading = true;
    this.errorMessage = '';
    forkJoin({
      instruments: this.instrumentService.getAll(),
      categories: this.investmentCategoryService.getAll(),
      meta: this.metaService.getMeta('instrument'),
    }).subscribe({
      next: ({ instruments, categories, meta }) => {
        this.instruments = instruments.response;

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

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions)
          .map(field => field.key === 'is_active' ? { ...field, defaultValue: true } : field);
        const baseCols = this.formFactory.getTableColumnsFromMetadata<Instrument>(this.formFields);
        this.columns = baseCols.map((col) => {
          if (col.key === 'category_id') {
            return { ...col, formatter: (value: number | null) => value == null ? 'labels.none' : categoryMap[value] ?? String(value) };
          }
          return col;
        });

        this.isLoading = false;
        this.cdr.detectChanges();
      },
      error: () => {
        this.errorMessage = 'crud.load_instruments';
        this.isLoading = false;
        this.cdr.detectChanges();
      },
    });
  }

  editInstrument(instrument: Instrument): void {
    this.openDialog(instrument);
  }

  addInstrument(): void {
    this.openDialog();
  }

  deleteInstrument(instrument: Instrument, confirmation: TemplateRef<{ data: Instrument }>): void {
    const id = instrument.id;
    if (id == null) {
      this.toastService.error('api.INSTRUMENT_NOT_FOUND');
      return;
    }

    this.dialog.open(confirmation, { data: instrument, role: 'alertdialog' }).afterClosed().pipe(
      filter(confirmed => confirmed === true),
      switchMap(() => this.instrumentService.delete(id)),
    ).subscribe({
      next: () => {
        this.instruments = this.instruments.filter(i => i.id !== id);
        this.toastService.success('api.INSTRUMENT_DELETED');
        this.cdr.detectChanges();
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
        fields: this.formFields,
        initialData: data ?? {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (!result) return;
      const { category_id, ...fields } = result;
      this.saveInstrument({ ...fields, category_id: category_id === '' ? null : category_id }, id);
    });
  }

  private saveInstrument(instrument: Instrument, id?: number): void {
    const save = id == null ? this.instrumentService.create(instrument) : this.instrumentService.update(id, instrument);
    save.subscribe({
      next: (response: ApiResponse<Instrument>) => {
        this.instruments = id == null
          ? [response.response, ...this.instruments]
          : this.instruments.map(item => item.id === id ? response.response : item);
        this.toastService.showToast(response, 'success');
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

}
