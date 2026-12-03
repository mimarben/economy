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
import { ExpenseBase as Expense } from '@expenses_models/ExpenseBase';
import { UserBase as User } from '@users_models/UserBase';
import { ExpenseCategoryBase as ExpenseCategory } from '@expenses_models/ExpenseCategoryBase';
import { SourceBase as Source } from '@finance_models/SourceBase';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { ExpenseService } from '@expenses_services/expense.service';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { ExpenseCategoryService } from '@expenses_services/expense-category.service';
import { UserService } from '@users_services/user.service';
import { AccountService } from '@finance_services/account.service';
import { SourceService } from '@finance_services/source.service';
import { CardService } from '@app/services/cards/cards.service';
import { CardBase as Card } from '@cards_models/CardBase';

const EXPENSE_FIELDS = [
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
] as const satisfies readonly (keyof Expense)[];

type ExpenseField = (typeof EXPENSE_FIELDS)[number];

const EXPENSE_FIELD_SET: ReadonlySet<string> = new Set(EXPENSE_FIELDS);

function isExpenseField(key: string): key is ExpenseField {
  return EXPENSE_FIELD_SET.has(key);
}

@Component({
  selector: 'app-expenses-component',
  standalone: true,
  imports: [DataTableComponent],
  templateUrl: './expenses.component.html',
  styleUrl: './expenses.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ExpensesComponent implements OnInit {
  readonly expenses = signal<Expense[]>([]);
  readonly columns = signal<DataTableColumn<Expense>[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  readonly defaultSort: DataTableSort = { active: 'date', direction: 'desc' };
  readonly pageSize = 20;

  formFields: FormFieldConfig[] = [];
  usersMap: Record<number, string> = {};
  categoriesMap: Record<number, string> = {};
  sourcesMap: Record<number, string> = {};
  accountsMap: Record<number, string> = {};
  cardsMap: Record<number, string> = {};

  constructor(
    private readonly expenseService: ExpenseService,
    private readonly expenseCategoryService: ExpenseCategoryService,
    private readonly dialog: MatDialog,
    private readonly toastService: ToastService,
    private readonly formFactory: FormFactoryService,
    private readonly metaService: MetaService,
    private readonly userService: UserService,
    private readonly accountService: AccountService,
    private readonly sourceService: SourceService,
    private readonly cardService: CardService,
    private readonly translate: TranslateService,
  ) {}

  ngOnInit(): void {
    this.loadExpenses();
  }

  loadExpenses(): void {
    this.isLoading.set(true);
    this.errorMessage.set('');

    forkJoin({
      expenses: this.expenseService.getAll(),
      users: this.userService.getUsers(),
      categories: this.expenseCategoryService.getAll(),
      sources: this.sourceService.getAll(),
      accounts: this.accountService.getAll(),
      cards: this.cardService.getCards(),
      meta: this.metaService.getMeta('expense'),
    })
      .pipe(finalize(() => this.isLoading.set(false)))
      .subscribe({
        next: ({ expenses, users, categories, sources, accounts, cards, meta }) => {
          this.expenses.set(expenses.response ?? []);

          const userRows = users?.response ?? [];
          this.usersMap = Object.fromEntries(
            userRows.map((user: User) => [
              user.id,
              `${user.name} ${user.surname1} ${user.surname2 || ''}`.trim(),
            ]),
          );

          const categoryRows = categories?.response ?? [];
          this.categoriesMap = Object.fromEntries(
            categoryRows.map((category: ExpenseCategory) => [category.id, category.name]),
          );

          const sourceRows = sources?.response ?? [];
          this.sourcesMap = Object.fromEntries(
            sourceRows.map((source: Source) => [source.id, source.name]),
          );

          const accountRows = accounts?.response ?? [];
          this.accountsMap = Object.fromEntries(
            accountRows.map((account: Account) => [account.id, account.name]),
          );

          const cardRows = cards?.response ?? [];
          this.cardsMap = Object.fromEntries(
            cardRows.map((card: Card) => [card.id, card.name]),
          );

          this.formFields = this.formFactory.enrichMetadataFields(meta.fields);
          this.columns.set(this.buildColumns(this.formFields));
        },
        error: (error: unknown) => {
          console.error('Error loading expenses:', error);
          this.errorMessage.set('crud.load_expenses');
        },
      });
  }

  openDialog(data?: Expense): void {
    this.isLoading.set(true);

    forkJoin({
      users: this.userService.getUsers(),
      categories: this.expenseCategoryService.getAll(),
      sources: this.sourceService.getAll(),
      accounts: this.accountService.getAll(),
      cards: this.cardService.getCards(),
    })
      .pipe(finalize(() => this.isLoading.set(false)))
      .subscribe({
        next: ({ users, categories, sources, accounts, cards }) => {
          const userRows = users?.response ?? [];
          const categoryRows = categories?.response ?? [];
          const sourceRows = sources?.response ?? [];
          const accountRows = accounts?.response ?? [];
          const cardRows = cards?.response ?? [];

          const enrichedConfig = this.formFields.map((field: FormFieldConfig) => {
            switch (field.key) {
              case 'user_id':
                return {
                  ...field,
                  options: userRows.map((user: User) => ({
                    value: user.id,
                    label: `${user.name} ${user.surname1} ${user.surname2 || ''}`.trim(),
                  })),
                };
              case 'category_id':
                return {
                  ...field,
                  options: categoryRows.map((category: ExpenseCategory) => ({
                    value: category.id,
                    label: category.name,
                  })),
                };
              case 'source_id':
                return {
                  ...field,
                  options: sourceRows.map((source: Source) => ({
                    value: source.id,
                    label: source.name,
                  })),
                };
              case 'account_id':
                return {
                  ...field,
                  options: accountRows.map((account: Account) => ({
                    value: account.id,
                    label: account.name,
                  })),
                };
              case 'card_id':
                return {
                  ...field,
                  options: cardRows.map((card: Card) => ({
                    value: card.id,
                    label: card.name,
                  })),
                };
              default:
                return field;
            }
          });

          const dialogRef = this.dialog.open(GenericDialogComponent, {
            data: {
              title: data ? 'dialogs.edit_expense' : 'dialogs.new_expense',
              fields: enrichedConfig,
              initialData: data || {},
            },
          });

          dialogRef.afterClosed().subscribe((result: Expense | undefined) => {
            if (!result) {
              return;
            }
            if (result.id !== undefined) {
              this.update(result);
            } else {
              this.create(result);
            }
          });
        },
        error: (error: unknown) => {
          console.error('Error loading expense form data:', error);
          this.errorMessage.set('crud.load_expenses');
        },
      });
  }

  edit(expense: Expense): void {
    this.openDialog(expense);
  }

  add(): void {
    this.openDialog();
  }

  update(expense: Expense): void {
    if (expense.id === undefined) {
      return;
    }
    this.expenseService.update(expense.id, expense).subscribe({
      next: (response: ApiResponse<Expense>) => {
        const updated = response.response;
        this.expenses.update((rows) =>
          rows.map((row) => (row.id === updated.id ? updated : row)),
        );
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (error: unknown) => {
        this.toastService.showError(error);
      },
    });
  }

  create(expense: Expense): void {
    this.expenseService.create(expense).subscribe({
      next: (response: ApiResponse<Expense>) => {
        this.expenses.update((rows) => [...rows, response.response]);
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (error: unknown) => {
        this.toastService.showError(error);
      },
    });
  }

  remove(expense: Expense): void {
    if (expense.id === undefined) {
      return;
    }
    this.expenseService.delete(expense.id).subscribe({
      next: (response) => {
        this.expenses.update((rows) => rows.filter((row) => row.id !== expense.id));
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (error: unknown) => {
        this.toastService.showError(error);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<Expense>[] {
    return fields.flatMap((field) => {
      if (!isExpenseField(field.key)) {
        return [];
      }
      const key = field.key;
      const column: DataTableColumn<Expense> = {
        field: key,
        header: field.label,
        type: this.columnType(key),
        sortable: true,
        minWidth: this.minWidthFor(key),
        formatter: this.formatterFor(key),
        filterOptions: this.filterOptionsFor(key, field),
      };

      if (key === 'amount') {
        column.tone = 'negative';
        column.currencyField = 'currency';
      }
      if (key === 'ignore_in_analysis' || key === 'is_personal') {
        column.align = 'center';
      }
      return [column];
    });
  }

  private columnType(key: ExpenseField): DataTableColumn<Expense>['type'] {
    switch (key) {
      case 'date':
        return 'date';
      case 'amount':
        return 'amount';
      case 'currency':
      case 'source_id':
      case 'category_id':
      case 'account_id':
      case 'card_id':
      case 'user_id':
      case 'ignore_in_analysis':
      case 'is_personal':
        return 'category';
      default:
        return 'text';
    }
  }

  private minWidthFor(key: ExpenseField): string | undefined {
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
    key: ExpenseField,
  ): ((value: unknown, row: Expense) => string) | undefined {
    switch (key) {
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
    key: ExpenseField,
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
