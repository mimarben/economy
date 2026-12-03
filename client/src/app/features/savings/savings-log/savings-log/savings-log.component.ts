import { Component, OnInit, ChangeDetectionStrategy, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { SavingLogBase as SavingLog } from '@savings_models/SavingLogBase';
import { SavingBase as Saving } from '@savings_models/SavingBase';
import { SourceBase as Source } from '@finance_models/SourceBase';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { SavingLogService } from '@savings_services/saving-log.service';
import { SavingService } from '@savings_services/saving.service';
import { UtilsService } from '@app/utils/utils.service';
import { SourceService } from '@finance_services/source.service';
import { MetaService } from '@core_services/meta.service';

@Component({
  selector: 'app-savings-log',
  imports: [DataTableComponent],
  templateUrl: './savings-log.component.html',
  styleUrl: './savings-log.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SavingsLogComponent implements OnInit {
  readonly savinglogs = signal<SavingLog[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  isFormValid = false;
  readonly columns = signal<DataTableColumn<SavingLog>[]>([]);
  savingMap: Record<number, string> = {};

  constructor(
    private savinglogService: SavingLogService,
    private savingService: SavingService,
    private sourceService: SourceService,
    private metaService: MetaService,
    private utilsService: UtilsService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    forkJoin({
      logs: this.savinglogService.getAll(),
      meta: this.metaService.getMeta('saving-log'),
      savings: this.savingService.getAll(),
      sources: this.sourceService.getAll(),
    }).subscribe({
      next: ({ logs, meta, savings, sources }) => {
        this.savinglogs.set(logs.response);

        this.savingMap = Object.fromEntries(
          savings.response.map((s: Saving) => [s.id as number, s.description || ''])
        );

        const relationOptions = {
          saving: savings.response.map((s: Saving) => ({ value: s.id as number, label: s.description || '' })),
          source: sources.response.map((s: Source) => ({ value: s.id as number, label: s.name })),
        };

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions);
        const baseCols = this.buildColumns(this.formFields);
        this.columns.set(baseCols.map((col) => {
          if (col.field === 'saving_id') return { ...col, formatter: (value: unknown) => this.savingMap[value as number] ?? String(value) };
          if (col.field === 'date') return { ...col, formatter: (value: unknown) => this.utilsService.formatDateShortStr(value as string) };
          return col;
        }));

        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_savings_log');
        this.isLoading.set(false);
      },
    });
  }

  editSavingLog(savinglog: SavingLog): void {
    this.openDialog(savinglog);
  }

  addSavingLog(): void {
    this.openDialog();
  }

  openDialog(data?: SavingLog): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_saving_log' : 'dialogs.new_saving_log',
        fields: this.formFields,
        initialData: data || {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateSavingLog(result) : this.createSavingLog(result);
      }
    });
  }

  updateSavingLog(savinglog: SavingLog): void {
    this.savinglogService.update(savinglog.id!, savinglog).subscribe({
      next: (response: ApiResponse<SavingLog>) => {
        const updated = response.response;
        this.savinglogs.update(arr => {
          const index = arr.findIndex((s) => s.id === updated.id);
          if (index !== -1) {
            const newArr = [...arr];
            newArr[index] = updated;
            return newArr;
          }
          return arr;
        });
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  createSavingLog(savinglog: SavingLog): void {
    this.savinglogService.create(savinglog).subscribe({
      next: (response: ApiResponse<SavingLog>) => {
        this.savinglogs.update(arr => [...arr, response.response]);
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<SavingLog>[] {
    return fields.map(field => ({
      field: field.key,
      header: field.label,
      type: this.columnType(field),
      sortable: true,
    })) as DataTableColumn<SavingLog>[];
  }

  private columnType(field: FormFieldConfig): DataTableColumn<SavingLog>['type'] {
    if (field.type === 'date') return 'date';
    if (field.type === 'checkbox') return 'category';
    if (field.type === 'number') return 'text';
    if (field.type === 'select' && field.options?.length) return 'category';
    return 'text';
  }
}