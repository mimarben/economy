import { ChangeDetectionStrategy, Component, OnInit, signal } from '@angular/core';
import { forkJoin, finalize } from 'rxjs';
import { MatDialog } from '@angular/material/dialog';
import { TranslateService } from '@ngx-translate/core';

import { DataTableComponent } from '@shared/data-table/data-table.component';
import {
  DataTableColumn,
  DataTableFilterOption,
  DataTableFilterPrimitive,
  DataTableSort,
} from '@shared/data-table/data-table.types';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { MetaService } from '@core_services/meta.service';
import { environment } from '@env/environment';
import { ApiResponse } from '@app/models/core/APIResponse';
import { IncomeBase as Income } from '@incomes_models/IncomeBase';
import { IncomeCategoryBase as IncomeCategory } from '@incomes_models/IncomeCategoryBase';
import { SourceBase as Source } from '@finance_models/SourceBase';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { UserBase as User } from '@users_models/UserBase';
import { CardBase as Card } from '@cards_models/CardBase';
import { IncomeService } from '@incomes_services/income.service';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { IncomeCategoryService } from '@incomes_services/income-category.service';
import { AccountService } from '@finance_services/account.service';
import { SourceService } from '@finance_services/source.service';
import { UserService } from '@users_services/user.service';
import { CardService } from '@app/services/cards/cards.service';

const INCOME_FIELDS = [
  'name',
  'description',
  'amount',
  'date',
  'currency',
  'source_id',
  'category_id',
  'account_id',
  'ignore_in_analysis',
  'card_id',
  'is_personal',
  'user_id',
] as const satisfies readonly (keyof Income)[];

type IncomeField = (typeof INCOME_FIELDS)[number];

const INCOME_FIELD_SET: ReadonlySet<string> = new Set(INCOME_FIELDS);

function isIncomeField(key: string): key is IncomeField {
  return INCOME_FIELD_SET.has(key);
}

@Component({
  selector: 'app-incomes-component',
  imports: [DataTableComponent],
  templateUrl: './incomes-component.html',
  styleUrl: './incomes-component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class IncomesComponent implements OnInit {
  readonly incomes = signal<Income[]>([]);
  readonly columns = signal<DataTableColumn<Income>[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  readonly defaultSort: DataTableSort = { active: 'date', direction: 'desc' };
  readonly pageSize = 20;

  formFields: FormFieldConfig[] = [];
  categoriesMap: Record<number, string> = {};
  sourcesMap: Record<number, string> = {};
  accountsMap: Record<number, string> = {};
  usersMap: Record<number, string> = {};
  cardsMap: Record<number, string> = {};

  constructor(
    private readonly incomeService: IncomeService,
    private readonly incomeCategoryService: IncomeCategoryService,
    private readonly dialog: MatDialog,
    private readonly toastService: ToastService,
    private readonly formFactory: FormFactoryService,
    private readonly metaService: MetaService,
    private readonly accountService: AccountService,
    private readonly sourceService: SourceService,
    private readonly userService: UserService,
    private readonly cardService: CardService,
    private readonly translate: TranslateService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    this.errorMessage.set('');

    forkJoin({
      incomes: this.incomeService.getAll(),
      meta: this.metaService.getMeta('income'),
      categories: this.incomeCategoryService.getAll(),
      sources: this.sourceService.getAll(),
      accounts: this.accountService.getAll(),
      users: this.userService.getUsers(),
      cards: this.cardService.getCards(),
    })
      .pipe(finalize(() => this.isLoading.set(false)))
      .subscribe({
        next: ({ incomes, meta, categories, sources, accounts, users, cards }) => {
          this.incomes.set(incomes.response ?? []);

          const categoryRows = categories?.response ?? [];
          this.categoriesMap = Object.fromEntries(
            categoryRows.map((category: IncomeCategory) => [category.id, category.name]),
          );

          const sourceRows = sources?.response ?? [];
          this.sourcesMap = Object.fromEntries(
            sourceRows.map((source: Source) => [source.id, source.name]),
          );

          const accountRows = accounts?.response ?? [];
          this.accountsMap = Object.fromEntries(
            accountRows.map((account: Account) => [account.id, account.name]),
          );

          const userRows = users?.response ?? [];
          this.usersMap = Object.fromEntries(
            userRows.map((user: User) => [
              user.id,
              `${user.name} ${user.surname1} ${user.surname2 || ''}`.trim(),
            ]),
          );

          const cardRows = cards?.response ?? [];
          this.cardsMap = Object.fromEntries(
            cardRows.map((card: Card) => [card.id, card.name]),
          );

          const relationOptions = {
            'income-category': categoryRows.map((category: IncomeCategory) => ({
              value: category.id as number,
              label: category.name,
            })),
            source: sourceRows.map((source: Source) => ({
              value: source.id as number,
              label: source.name,
            })),
            account: accountRows.map((account: Account) => ({
              value: account.id as number,
              label: account.name,
            })),
            user: userRows.map((user: User) => ({
              value: user.id as number,
              label: `${user.name} ${user.surname1} ${user.surname2 || ''}`.trim(),
            })),
            card: cardRows.map((card: Card) => ({
              value: card.id as number,
              label: card.name,
            })),
          };

          this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions);
          this.columns.set(this.buildColumns(this.formFields));
        },
        error: () => {
          this.errorMessage.set('crud.load_income');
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

    dialogRef.afterClosed().subscribe((result: Income | undefined) => {
      if (!result) {
        return;
      }
      if (result.id !== undefined) {
        this.update(result);
      } else {
        this.create(result);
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
    if (income.id === undefined) {
      return;
    }
    this.incomeService.update(income.id, income).subscribe({
      next: (response: ApiResponse<Income>) => {
        const updated = response.response;
        this.incomes.update((rows) =>
          rows.map((row) => (row.id === updated.id ? updated : row)),
        );
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (error: unknown) => {
        this.toastService.showError(error);
      },
    });
  }

  create(income: Income): void {
    this.incomeService.create(income).subscribe({
      next: (response: ApiResponse<Income>) => {
        this.incomes.update((rows) => [...rows, response.response]);
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (error: unknown) => {
        this.toastService.showError(error);
      },
    });
  }

  remove(income: Income): void {
    if (income.id === undefined) {
      return;
    }
    this.incomeService.delete(income.id).subscribe({
      next: (response) => {
        this.incomes.update((rows) => rows.filter((row) => row.id !== income.id));
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (error: unknown) => {
        this.toastService.showError(error);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<Income>[] {
    return fields.flatMap((field) => {
      if (!isIncomeField(field.key)) {
        return [];
      }
      const key = field.key;
      const column: DataTableColumn<Income> = {
        field: key,
        header: field.label,
        type: this.columnType(key),
        sortable: true,
        minWidth: this.minWidthFor(key),
        formatter: this.formatterFor(key),
        filterOptions: this.filterOptionsFor(key, field),
      };

      if (key === 'amount') {
        column.tone = 'positive';
        column.currencyField = 'currency';
      }
      if (key === 'ignore_in_analysis' || key === 'is_personal') {
        column.align = 'center';
      }
      return [column];
    });
  }

  private columnType(key: IncomeField): DataTableColumn<Income>['type'] {
    switch (key) {
      case 'date':
        return 'date';
      case 'amount':
        return 'amount';
      case 'currency':
      case 'source_id':
      case 'category_id':
      case 'account_id':
      case 'ignore_in_analysis':
      case 'card_id':
      case 'user_id':
      case 'is_personal':
        return 'category';
      default:
        return 'text';
    }
  }

  private minWidthFor(key: IncomeField): string | undefined {
    switch (key) {
      case 'name':
        return '12rem';
      case 'description':
        return '18rem';
      case 'amount':
        return '9rem';
      case 'date':
        return '8rem';
      case 'currency':
        return '7rem';
      case 'category_id':
      case 'account_id':
      case 'source_id':
      case 'user_id':
      case 'card_id':
        return '10rem';
      case 'ignore_in_analysis':
      case 'is_personal':
        return '9rem';
      default:
        return undefined;
    }
  }

  private formatterFor(
    key: IncomeField,
  ): ((value: unknown, row: Income) => string) | undefined {
    switch (key) {
      case 'name':
        return (value: unknown, row: Income) =>
          value ? String(value) : row.description || '—';
      case 'category_id':
        return this.mapFormatter(this.categoriesMap);
      case 'source_id':
        return this.mapFormatter(this.sourcesMap);
      case 'account_id':
        return this.mapFormatter(this.accountsMap);
      case 'card_id':
        return this.mapFormatter(this.cardsMap);
      case 'user_id':
        return this.mapFormatter(this.usersMap);
      case 'ignore_in_analysis':
      case 'is_personal':
        return (value: unknown) =>
          value === null || value === undefined ? '—' : value ? 'labels.yes' : 'labels.no';
      case 'currency':
        return (value: unknown) =>
          value === null || value === undefined ? '—' : String(value);
      default:
        return undefined;
    }
  }

  private mapFormatter(map: Record<number, string>): (value: unknown) => string {
    return (value: unknown) => {
      if (value === null || value === undefined) {
        return '—';
      }
      const id = typeof value === 'number' ? value : Number(value);
      if (!Number.isFinite(id)) {
        return String(value);
      }
      return map[id] ?? String(value);
    };
  }

  private filterOptionsFor(
    key: IncomeField,
    field: FormFieldConfig,
  ): readonly DataTableFilterOption[] | undefined {
    switch (key) {
      case 'category_id':
        return this.optionsFromMap(this.categoriesMap);
      case 'source_id':
        return this.optionsFromMap(this.sourcesMap);
      case 'account_id':
        return this.optionsFromMap(this.accountsMap);
      case 'card_id':
        return this.optionsFromMap(this.cardsMap);
      case 'user_id':
        return this.optionsFromMap(this.usersMap);
      case 'currency':
        return this.optionsFromField(field);
      case 'ignore_in_analysis':
      case 'is_personal':
        return [
          { value: true, label: this.translate.instant('labels.yes') },
          { value: false, label: this.translate.instant('labels.no') },
        ];
      default:
        return undefined;
    }
  }

  private optionsFromMap(map: Record<number, string>): DataTableFilterOption[] {
    return Object.entries(map).map(([id, label]) => ({ value: Number(id), label }));
  }

  private optionsFromField(field: FormFieldConfig): DataTableFilterOption[] {
    return (field.options ?? []).flatMap((option) =>
      this.isFilterPrimitive(option.value)
        ? [{ value: option.value, label: option.label }]
        : [],
    );
  }

  private isFilterPrimitive(value: unknown): value is DataTableFilterPrimitive {
    return typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean';
  }
}
