import { Component, ChangeDetectorRef, OnInit } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { GenericTableComponent, TableColumn } from '@shared/generic-table/generic-table.component';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { MetaService } from '@core_services/meta.service';
import { environment } from '@env/environment';
import { Instrument } from '@investments_models/Instrument';
import { InvestmentCategoryBase as InvestmentCategory } from '@investments_models/InvestmentCategoryBase';
import { InstrumentService } from '@investments_services/instrument.service';
import { InvestmentCategoryService } from '@investments_services/investment-category.service';

@Component({
  selector: 'app-instruments',
  imports: [GenericTableComponent],
  templateUrl: './instruments.component.html',
  styleUrl: './instruments.component.css'
})
export class InstrumentsComponent implements OnInit {
  instruments: Instrument[] = [];
  filterValue = '';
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

  private loadInitialData(): void {
    this.isLoading = true;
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
          'investment-category': categories.response.map(
            (c: InvestmentCategory) => ({ value: c.id as number, label: c.name })
          ),
        };

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions);
        const baseCols = this.formFactory.getTableColumnsFromMetadata<Instrument>(this.formFields);
        this.columns = baseCols.map((col) => {
          if (col.key === 'category_id') return { ...col, formatter: (v: number) => categoryMap[v] ?? String(v) };
          return col;
        });

        this.isLoading = false;
        this.cdr.detectChanges();
      },
      error: () => {
        this.errorMessage = 'Error loading instruments';
        this.isLoading = false;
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
    if (!confirm(`Delete instrument "${instrument.name}"?`)) return;
    this.instrumentService.delete(instrument.id!).subscribe({
      next: () => {
        this.instruments = this.instruments.filter(i => i.id !== instrument.id);
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showToast(err.error as ApiResponse<Instrument>, environment.toastType.Error, {});
      },
    });
  }

  openDialog(data?: Instrument): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'Edit Instrument' : 'New Instrument',
        fields: this.formFields,
        initialData: data || {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateInstrument(result) : this.createInstrument(result);
      }
    });
  }

  private updateInstrument(instrument: Instrument): void {
    this.instrumentService.update(instrument.id!, instrument).subscribe({
      next: (response: ApiResponse<Instrument>) => {
        const updated = response.response;
        const index = this.instruments.findIndex((i) => i.id === updated.id);
        if (index !== -1) {
          this.instruments[index] = updated;
          this.instruments = [...this.instruments];
        }
        this.toastService.showToast(response, environment.toastType.Success, {});
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showToast(err.error as ApiResponse<string>, environment.toastType.Error, {});
      },
    });
  }

  private createInstrument(instrument: Instrument): void {
    this.instrumentService.create(instrument).subscribe({
      next: (response: ApiResponse<Instrument>) => {
        this.instruments.push(response.response);
        this.instruments = [...this.instruments];
        this.toastService.showToast(response, environment.toastType.Success, {});
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showToast(err.error as ApiResponse<string>, environment.toastType.Error, {});
      },
    });
  }

  applyFilter(event: Event) {
    this.filterValue = (event.target as HTMLInputElement).value.trim().toLowerCase();
  }
}
