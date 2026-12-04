import { Component, ChangeDetectionStrategy, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { SavingBase as Saving } from '@savings_models/SavingBase';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { SavingService } from '@savings_services/saving.service';
import { AccountService } from '@finance_services/account.service';
import { MetaService } from '@core_services/meta.service';
import { UtilsService } from '@app/utils/utils.service';

@Component({
  selector: 'app-savings',
  imports: [DataTableComponent],
  templateUrl: './savings.component.html',
  styleUrl: './savings.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SavingsComponent implements OnInit {
  readonly savings = signal<Saving[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  isFormValid = false;
  readonly columns = signal<DataTableColumn<Saving>[]>([]);
  accountsMap: Record<number, string> = {};

  constructor(
    private savingService: SavingService,
    private accountService: AccountService,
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
      savings: this.savingService.getAll(),
      meta: this.metaService.getMeta('saving'),
      accounts: this.accountService.getAll(),
    }).subscribe({
      next: ({ savings, meta, accounts }) => {
        this.savings.set(savings.response);

        this.accountsMap = Object.fromEntries(
          accounts.response.map((a: Account) => [a.id as number, a.name])
        );

        const relationOptions = {
          account: accounts.response.map((a: Account) => ({ value: a.id as number, label: a.name })),
        };

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions);
        const baseCols = this.buildColumns(this.formFields);
        this.columns.set(baseCols.map((col) => {
          if (col.field === 'account_id') return { ...col, formatter: (value: unknown) => this.accountsMap[value as number] ?? String(value) };
          if (col.field === 'date') return { ...col, formatter: (value: unknown) => this.utilsService.formatDateLong(value as string) };
          return col;
        }));

        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_savings');
        this.isLoading.set(false);
      },
    });
  }

  editSaving(saving: Saving): void {
    this.openDialog(saving);
  }

  addSaving(): void {
    this.openDialog();
  }

  openDialog(data?: Saving): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_saving' : 'dialogs.new_saving',
        fields: this.formFields,
        initialData: data || {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateSaving(result) : this.createSaving(result);
      }
    });
  }

  updateSaving(saving: Saving): void {
    this.savingService.update(saving.id!, saving).subscribe({
      next: (response: ApiResponse<Saving>) => {
        const updated = response.response;
        this.savings.update(arr => {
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
      error: (err: any) => {
        this.toastService.showError(err);
      },
    });
  }

  createSaving(saving: Saving): void {
    this.savingService.create(saving).subscribe({
      next: (response: ApiResponse<Saving>) => {
        this.savings.update(arr => [...arr, response.response]);
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err: any) => {
        this.toastService.showError(err);
      },
    });
  }

  deleteSaving(saving: Saving): void {
    this.savingService.delete(saving.id!).subscribe({
      next: (response: ApiResponse<Saving>) => {
        this.savings.update(items => items.filter(item => item.id !== saving.id));
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err: any) => {
        this.toastService.showError(err);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<Saving>[] {
    return fields.map(field => ({
      field: field.key,
      header: field.label,
      type: this.columnType(field),
      sortable: true,
      ...(field.key === 'amount' ? { currencyField: 'currency', footer: 'none' as const } : {}),
    })) as DataTableColumn<Saving>[];
  }

  private columnType(field: FormFieldConfig): DataTableColumn<Saving>['type'] {
    if (field.type === 'date') return 'date';
    if (field.type === 'checkbox') return 'category';
    if (field.key === 'amount') return 'amount';
    if (field.type === 'number') return 'text';
    if (field.type === 'select' && field.options?.length) return 'category';
    return 'text';
  }
}