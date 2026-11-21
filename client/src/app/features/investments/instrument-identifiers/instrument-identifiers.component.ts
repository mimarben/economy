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
import { Instrument, toInstrumentOption } from '@investments_models/Instrument';
import { InstrumentIdentifier } from '@investments_models/InstrumentIdentifier';
import { InstrumentService } from '@investments_services/instrument.service';
import { InstrumentIdentifierService } from '@investments_services/instrument-identifier.service';

const IDENTIFIER_TYPES = ['ISIN', 'TICKER', 'SYMBOL', 'PROVIDER', 'INTERNAL'];

@Component({
  selector: 'app-instrument-identifiers',
  imports: [GenericTableComponent],
  templateUrl: './instrument-identifiers.component.html',
  styleUrl: './instrument-identifiers.component.css'
})
export class InstrumentIdentifiersComponent implements OnInit {
  identifiers: InstrumentIdentifier[] = [];
  filterValue = '';
  errorMessage = '';
  isLoading = false;
  formFields: FormFieldConfig[] = [];
  columns: TableColumn<InstrumentIdentifier>[] = [];

  constructor(
    private instrumentIdentifierService: InstrumentIdentifierService,
    private instrumentService: InstrumentService,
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
      identifiers: this.instrumentIdentifierService.getAll(),
      instruments: this.instrumentService.getAll(),
      meta: this.metaService.getMeta('instrument-identifier'),
    }).subscribe({
      next: ({ identifiers, instruments, meta }) => {
        this.identifiers = identifiers.response;

        const instrumentMap = Object.fromEntries(
          instruments.response.map((i: Instrument) => [i.id as number, i.name])
        );
        const relationOptions = {
          instrument: instruments.response.map(toInstrumentOption),
        };

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions);

        // identifier_type: select estático (ISIN/TICKER/...)
        const typeField = this.formFields.find(f => f.key === 'identifier_type');
        if (typeField) {
          typeField.type = 'select';
          typeField.options = IDENTIFIER_TYPES.map(t => ({ value: t, label: t }));
          typeField.defaultValue = 'ISIN';
        }

        const baseCols = this.formFactory.getTableColumnsFromMetadata<InstrumentIdentifier>(this.formFields);
        this.columns = baseCols.map((col) => {
          if (col.key === 'instrument_id') return { ...col, formatter: (v: number) => instrumentMap[v] ?? String(v) };
          return col;
        });

        this.isLoading = false;
        this.cdr.detectChanges();
      },
      error: () => {
        this.errorMessage = 'Error loading instrument identifiers';
        this.isLoading = false;
      },
    });
  }

  editIdentifier(identifier: InstrumentIdentifier): void {
    this.openDialog(identifier);
  }

  addIdentifier(): void {
    this.openDialog();
  }

  deleteIdentifier(identifier: InstrumentIdentifier): void {
    if (!confirm(`Delete identifier "${identifier.value}"?`)) return;
    this.instrumentIdentifierService.delete(identifier.id!).subscribe({
      next: () => {
        this.identifiers = this.identifiers.filter(i => i.id !== identifier.id);
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showToast(err.error as ApiResponse<InstrumentIdentifier>, environment.toastType.Error, {});
      },
    });
  }

  openDialog(data?: InstrumentIdentifier): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'Edit Identifier' : 'New Identifier',
        fields: this.formFields,
        initialData: data || {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateIdentifier(result) : this.createIdentifier(result);
      }
    });
  }

  private updateIdentifier(identifier: InstrumentIdentifier): void {
    this.instrumentIdentifierService.update(identifier.id!, identifier).subscribe({
      next: (response: ApiResponse<InstrumentIdentifier>) => {
        const updated = response.response;
        const index = this.identifiers.findIndex((i) => i.id === updated.id);
        if (index !== -1) {
          this.identifiers[index] = updated;
          this.identifiers = [...this.identifiers];
        }
        this.toastService.showToast(response, environment.toastType.Success, {});
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showToast(err.error as ApiResponse<string>, environment.toastType.Error, {});
      },
    });
  }

  private createIdentifier(identifier: InstrumentIdentifier): void {
    this.instrumentIdentifierService.create(identifier).subscribe({
      next: (response: ApiResponse<InstrumentIdentifier>) => {
        this.identifiers.push(response.response);
        this.identifiers = [...this.identifiers];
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
