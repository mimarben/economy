import { Component, OnInit, ChangeDetectionStrategy, signal } from '@angular/core';
import { forkJoin } from 'rxjs';
import { MatDialog } from '@angular/material/dialog';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { ApiResponse } from '@app/models/core/APIResponse';
import { IncomeBase as Income } from '@incomes_models/IncomeBase';
import { IncomeCategoryBase as IncomeCategory } from '@incomes_models/IncomeCategoryBase';
import { SourceBase as Source } from '@finance_models/SourceBase';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { IncomeService } from '@incomes_services/income.service';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { UtilsService } from '@app/utils/utils.service';
import { IncomeCategoryService } from '@incomes_services/income-category.service';
import { AccountService } from '@finance_services/account.service';
import { SourceService } from '@finance_services/source.service';
import { MetaService } from '@core_services/meta.service';

@Component({
  selector: 'app-incomes-component',
  imports: [DataTableComponent],
  templateUrl: './incomes-component.html',
  styleUrl: './incomes-component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class IncomesComponent implements OnInit {
  readonly incomes = signal<Income[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  readonly columns = signal<DataTableColumn<Income>[]>([]);
  categoryMap: Record<number, string> = {};
  accountsMap: Record<number, string> = {};
  sourcesMap: Record<number, string> = {};

  constructor(
    private incomeService: IncomeService,
    private incomecategoryService: IncomeCategoryService,
    private utilsService: UtilsService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
    private accountService: AccountService,
    private sourceService: SourceService
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    forkJoin({
      incomes: this.incomeService.getAll(),
      meta: this.metaService.getMeta('income'),
      categories: this.incomecategoryService.getAll(),
      sources: this.sourceService.getAll(),
      accounts: this.accountService.getAll(),
    }).subscribe({
      next: ({ incomes, meta, categories, sources, accounts }) => {
        this.incomes.set(incomes.response || []);

        this.categoryMap = Object.fromEntries(
          categories.response.map((c: IncomeCategory) => [c.id as number, c.name])
        );
        this.sourcesMap = Object.fromEntries(
          sources.response.map((s: Source) => [s.id as number, s.name])
        );
        this.accountsMap = Object.fromEntries(
          accounts.response.map((a: Account) => [a.id as number, a.name])
        );

        const relationOptions = {
          'income-category': categories.response.map((c: IncomeCategory) => ({ value: c.id as number, label: c.name })),
          source: sources.response.map((s: Source) => ({ value: s.id as number, label: s.name })),
          account: accounts.response.map((a: Account) => ({ value: a.id as number, label: a.name })),
        };

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions);
        const baseCols = this.buildColumns(this.formFields);
        this.columns.set(baseCols.map((col) => {
          if (col.field === 'category_id') return { ...col, formatter: (value: unknown) => this.categoryMap[value as number] ?? String(value) };
          if (col.field === 'source_id') return { ...col, formatter: (value: unknown) => this.sourcesMap[value as number] ?? String(value) };
          if (col.field === 'account_id') return { ...col, formatter: (value: unknown) => this.accountsMap[value as number] ?? String(value) };
          if (col.field === 'date') return { ...col, formatter: (value: unknown) => this.utilsService.formatDateShortStr(value as string) };
          return col;
        }));

        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_income');
        this.isLoading.set(false);
      },
    });
  }

  openDialog(data?: Income): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_income' : 'dialogs.new_income',
        fields: this.formFields,
        initialData: data || {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.update(result) : this.create(result);
      }
    });
  }

  edit(income: Income): void {
    this.openDialog(income);
  }

  add(): void {
    this.openDialog();
  }

  update(income: Income): void {
    this.incomeService.update(income.id!, income).subscribe({
      next: (response: ApiResponse<Income>) => {
        const updated = response.response;
        this.incomes.update(arr => {
          const index = arr.findIndex((h) => h.id === updated.id);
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

  create(income: Income): void {
    this.incomeService.create(income).subscribe({
      next: (response: ApiResponse<Income>) => {
        this.incomes.update(arr => [...arr, response.response]);
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<Income>[] {
    return fields.map(field => ({
      field: field.key,
      header: field.label,
      type: this.columnType(field),
      sortable: true,
    })) as DataTableColumn<Income>[];
  }

  private columnType(field: FormFieldConfig): DataTableColumn<Income>['type'] {
    if (field.type === 'date') return 'date';
    if (field.type === 'checkbox') return 'category';
    if (field.type === 'number') return 'text';
    if (field.type === 'select' && field.options?.length) return 'category';
    return 'text';
  }
}