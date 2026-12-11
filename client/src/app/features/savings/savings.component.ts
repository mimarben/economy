import { CommonModule } from '@angular/common';
import { Component, ChangeDetectionStrategy, OnInit, computed, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { FormGroup } from '@angular/forms';
import { forkJoin, switchMap } from 'rxjs';
import { addMonths } from 'date-fns';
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
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';

@Component({
  selector: 'app-savings',
  standalone: true,
  imports: [CommonModule, TranslateModule, DataTableComponent, ...MATERIAL_IMPORTS],
  templateUrl: './savings.component.html',
  styleUrl: './savings.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SavingsComponent implements OnInit {
  readonly savings = signal<Saving[]>([]);
  readonly activeDeposits = computed(() =>
    this.savings().filter(saving =>
      saving.is_term_deposit && (saving.status ?? 'active') === 'active'
    )
  );
  readonly depositPrincipal = computed(() =>
    this.activeDeposits().reduce((total, saving) => total + Number(saving.amount || 0), 0)
  );
  readonly netInterest = computed(() =>
    this.activeDeposits().reduce((total, saving) => total + Number(saving.net_interest || 0), 0)
  );
  readonly nextMaturity = computed(() => {
    const future = this.activeDeposits()
      .map(saving => saving.maturity_date)
      .filter((date): date is string => Boolean(date))
      .sort();
    return future[0] ?? null;
  });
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
    private translate: TranslateService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    this.savingService.processMatured().pipe(
      switchMap(() => forkJoin({
        savings: this.savingService.getAll(),
        meta: this.metaService.getMeta('saving'),
        accounts: this.accountService.getAll(),
      })),
    ).subscribe({
      next: ({ savings, meta, accounts }) => {
        this.savings.set(savings.response);

        this.accountsMap = Object.fromEntries(
          accounts.response.map((a: Account) => [a.id as number, a.name])
        );

        const relationOptions = {
          account: accounts.response.map((a: Account) => ({ value: a.id as number, label: a.name })),
        };

        this.formFields = this.configureDepositFields(
          this.formFactory.enrichMetadataFields(meta.fields, relationOptions),
        );
        const baseCols = this.buildColumns(this.formFields);
        const formattedColumns = baseCols.map((col) => {
          if (col.field === 'account_id') return { ...col, formatter: (value: unknown) => this.accountsMap[value as number] ?? String(value) };
          if (col.field === 'date') return { ...col, formatter: (value: unknown) => this.utilsService.formatDateShortStr(value as string) };
          if (col.field === 'maturity_date') return { ...col, formatter: (value: unknown) => value ? this.utilsService.formatDateShortStr(value as string) : '—' };
          if (col.field === 'annual_interest_rate' || col.field === 'tax_rate') return { ...col, type: 'percentage' as const };
          return col;
        });
        this.columns.set([...formattedColumns, ...this.depositSummaryColumns()]);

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

  formatCurrency(value: number): string {
    return new Intl.NumberFormat('es-ES', {
      style: 'currency',
      currency: 'EUR',
      maximumFractionDigits: 2,
    }).format(value);
  }

  formatDate(value: string): string {
    return this.utilsService.formatDateShortStr(value);
  }

  addSaving(): void {
    this.openDialog();
  }

  openDialog(data?: Saving): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_saving' : 'dialogs.new_saving',
        description: data ? undefined : 'dialogs.deposit_help',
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

  private configureDepositFields(fields: FormFieldConfig[]): FormFieldConfig[] {
    return fields.map((field) => {
      if (field.key === 'is_term_deposit') {
        return { ...field, defaultValue: false };
      }
      if (field.key === 'term_months') {
        return {
          ...field,
          defaultValue: 3,
          min: 1,
          max: 120,
          visibleWhen: (form) => form.get('is_term_deposit')?.value === true,
          requiredWhen: (form) => form.get('is_term_deposit')?.value === true,
          onChange: (months, form) => this.updateMaturityDate(form, months),
        };
      }
      if (field.key === 'maturity_date') {
        return {
          ...field,
          defaultValue: addMonths(new Date(), 3),
          visibleWhen: (form) => form.get('is_term_deposit')?.value === true,
        };
      }
      if (field.key === 'annual_interest_rate' || field.key === 'tax_rate') {
        return {
          ...field,
          min: 0,
          max: 100,
          defaultValue: field.key === 'tax_rate' ? 19 : 0,
          visibleWhen: (form) => form.get('is_term_deposit')?.value === true,
          requiredWhen: (form) => form.get('is_term_deposit')?.value === true,
        };
      }
      if (field.key === 'date') {
        return {
          ...field,
          onChange: (_value, form) =>
            this.updateMaturityDate(form, form.get('term_months')?.value),
        };
      }
      return field;
    });
  }

  private updateMaturityDate(form: FormGroup | undefined, months: unknown): void {
    const openingDate = form?.get('date')?.value;
    const parsedMonths = Number(months);
    if (!(openingDate instanceof Date) || !Number.isInteger(parsedMonths) || parsedMonths < 1) {
      return;
    }
    form?.get('maturity_date')?.setValue(addMonths(openingDate, parsedMonths), { emitEvent: false });
  }

  private depositSummaryColumns(): DataTableColumn<Saving>[] {
    return [
      {
        field: 'gross_interest',
        header: 'fields.gross_interest',
        type: 'amount',
        currencyField: 'currency',
        footer: 'none',
      },
      {
        field: 'tax_amount',
        header: 'fields.tax_amount',
        type: 'amount',
        currencyField: 'currency',
        tone: 'negative',
        footer: 'none',
      },
      {
        field: 'net_interest',
        header: 'fields.net_interest',
        type: 'amount',
        currencyField: 'currency',
        tone: 'positive',
        footer: 'none',
      },
      {
        field: 'maturity_amount',
        header: 'fields.maturity_amount',
        type: 'amount',
        currencyField: 'currency',
        footer: 'none',
      },
      {
        field: 'status',
        header: 'fields.status',
        type: 'category',
        formatter: (value) =>
          this.translate.instant(`enum.saving_status.${String(value)}`),
      },
    ];
  }
}