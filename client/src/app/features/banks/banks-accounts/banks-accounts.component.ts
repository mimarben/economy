import { Component, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatDialog } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { MatInputModule } from '@angular/material/input';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { forkJoin, finalize } from 'rxjs';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { BankBase as Bank } from '@finance_models/BankBase';
import { UserBase as User } from '@users_models/UserBase';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { AccountService } from '@finance_services/account.service';
import { TransferService } from '@finance_services/transfer.service';
import { ApiResponse } from '@app/models/core/APIResponse';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { BankService } from '@finance_services/bank.service';
import { UserService } from '@users_services/user.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { MetaService } from '@core_services/meta.service';
import { ImportOriginBase as ImportOrigin } from '@import_models/import-originBase';
import { ImportProfileBase as ImportProfile } from '@import_models/import-profileBase';
import { ImportOriginsService, ImportProfilesService } from '@import_services/import-profiles.service';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';

@Component({
  selector: 'app-banks-accounts',
  imports: [
    DataTableComponent,
    MatButtonModule,
    MatIconModule,
    MatFormFieldModule,
    MatSelectModule,
    MatInputModule,
    MatDatepickerModule,
    FormsModule,
    TranslateModule,
    ...MATERIAL_IMPORTS,
  ],
  templateUrl: './banks-accounts.component.html',
  styleUrl: './banks-accounts.component.css'
})
export class BanksAccountsComponent implements OnInit {
  readonly accounts = signal<Account[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  readonly columns = signal<DataTableColumn<Account>[]>([]);
  formFields: FormFieldConfig[] = [];
  isFormValid = false;
  banks: Bank[] = [];
  users: User[] = [];
  origins: ImportOrigin[] = [];
  profiles: ImportProfile[] = [];

  constructor(
    private accountService: AccountService,
    private transferService: TransferService,
    private bankService: BankService,
    private userService: UserService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
    private importOriginsService: ImportOriginsService,
    private importProfilesService: ImportProfilesService,
    private translate: TranslateService,
  ) {}

  ngOnInit() {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    forkJoin({
      accounts: this.accountService.getAll(),
      banks: this.bankService.getBanks(),
      users: this.userService.getUsers(),
      origins: this.importOriginsService.getOrigins(),
      profiles: this.importProfilesService.getProfiles(),
      meta: this.metaService.getMeta('account'),
    })
      .pipe(finalize(() => this.isLoading.set(false)))
      .subscribe({
      next: ({ accounts, banks, users, origins, profiles, meta }) => {
        this.accounts.set(accounts.response as Account[]);
        console.log('[BanksAccounts] accounts loaded:', this.accounts());
        this.banks = banks.response;
        this.users = users.response;
        this.origins = origins.response;
        this.profiles = profiles.response;

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, {
          bank: this.banks.map((bank) => ({ value: bank.id!, label: bank.name })),
          bank_id: this.banks.map((bank) => ({ value: bank.id!, label: bank.name })),
          user: this.users.map((user) => ({ value: user.id!, label: `${user.name} (${user.email})` })),
          user_ids: this.users.map((user) => ({ value: user.id!, label: `${user.name} (${user.email})` })),
          'import-origin': this.origins.map((origin) => ({ value: origin.id, label: origin.name })),
          import_origin_id: this.origins.map((origin) => ({ value: origin.id, label: origin.name })),
          'import-profile': this.profiles.map((profile) => ({ value: profile.id, label: profile.name })),
          import_profile_id: this.profiles.map((profile) => ({ value: profile.id, label: profile.name })),
        })
        .filter((field) => field.key !== 'user_id')
        .map((field) => {
          if (field.key !== 'user_ids') {
            if (field.key === 'description') {
              return { ...field, fullWidth: true };
            }
            if (field.key === 'initial_balance') {
              return { ...field, label: 'fields.opening_balance' };
            }
            if (field.key === 'balance') {
              return { ...field, label: 'fields.current_balance_absolute' };
            }
            if (field.key === 'balance_date') {
              return { ...field, defaultValue: new Date() };
            }
            return field;
          }
          return {
            ...field,
            label: 'labels.account_users',
            multiple: true,
            fullWidth: true,
          };
        });
        if (!this.formFields.some((field) => field.key === 'wealth_type')) {
          this.formFields.push({
            key: 'wealth_type',
            label: 'labels.account_wealth_type',
            type: 'select',
            required: true,
            defaultValue: 'bank',
            options: [
              { value: 'bank', label: 'labels.account_wealth_bank' },
              { value: 'investment', label: 'labels.account_wealth_investment' },
              { value: 'mixed', label: 'labels.account_wealth_mixed' },
            ],
          });
        }

        this.columns.set([
          ...this.buildColumns(this.formFields),
          {
            field: 'balance_reconciled',
            header: 'labels.balance_reconciliation',
            type: 'category',
            sortable: true,
            formatter: (value: unknown) => this.translate.instant(
              value === true ? 'labels.reconciled' : 'labels.not_reconciled',
            ),
          },
        ]);

        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_accounts');
        this.isLoading.set(false);
      },
    });
  }

  private columnType(key: string): DataTableColumn<Account>['type'] {
    switch (key) {
      case 'iban':
      case 'name':
        return 'text';
      case 'balance':
      case 'initial_balance':
        return 'amount';
      case 'bank_id':
      case 'users':
      case 'user_ids':
        return 'category';
      default:
        return 'text';
    }
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<Account>[] {
    return fields
      .filter(column => !['balance', 'balance_date', 'balance_note', 'import_origin_id', 'import_profile_id', 'description'].includes(column.key))
      .map((field) => {
        const rawKey: string = field.key;
        const key = rawKey as Extract<keyof Account, string>;
        const col: DataTableColumn<Account> = {
          field: key,
          header: field.label,
          type: this.columnType(rawKey),
          sortable: true,
        };

        if (rawKey === 'bank_id') {
          col.formatter = (value: unknown) => this.getBankName(value as number);
        }

        if (rawKey === 'users' || rawKey === 'user_ids') {
          col.field = 'users' as Extract<keyof Account, string>;
          col.header = 'labels.users';
          col.sortable = false;
          col.formatter = (_: unknown, row: Account) => this.formatUsers(row.users ?? []);
        }

        if (rawKey === 'iban') {
          col.header = 'labels.iban';
        }

        if (rawKey === 'initial_balance') {
          col.field = 'balance' as Extract<keyof Account, string>;
          col.header = 'labels.balance';
        }

        return col;
      });
  }

  getBankName(bankId: number): string {
    const bank = this.banks.find(b => b.id === bankId);
    return bank?.name || 'Unknown Bank';
  }
  formatUsers(users: any[]): string {
    if (!users || users.length === 0) return 'labels.no_users';
    return users
      .map((user) => [user.name, user.surname1].filter(Boolean).join(' '))
      .join(', ');
  }

  editAccount(account: Account): void {
    this.openDialog(account);
  }

  addAccount(): void {
    this.openDialog();
  }

  openDialog(data?: Account): void {
    const initialData = data
      ? {
          ...data,
          user_ids: (data.users ?? [])
            .map((user) => user.id)
            .filter((id): id is number => typeof id === 'number'),
        }
      : {};
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      width: 'min(960px, calc(100vw - 32px))',
      maxWidth: '960px',
      data: {
        title: data ? 'dialogs.edit_account' : 'dialogs.new_account',
        description: data ? 'dialogs.edit_account_balance_help' : 'dialogs.new_account_balance_help',
        fields: this.formFields.filter((field) =>
          data ? field.key !== 'initial_balance' : field.key !== 'balance',
        ),
        initialData,
        wide: true,
      }
    });

    dialogRef.afterClosed().subscribe(result => {
      if (result) {
        const payload = this.normalizeAccountPayload(result);
        const isSameBalance =
          data?.id != null
          && Number(data.balance) === Number(payload.balance)
          && Boolean(payload.balance_note);
        if (isSameBalance) {
          this.reconcileAccount(payload);
        } else {
          payload.id ? this.updateAccount(payload) : this.createAccount(payload);
        }
      }
    });
  }

  reconcileAccount(account: Account): void {
    this.accountService.reconcileBalance(
      account.id!,
      Number(account.balance),
      account.balance_date ?? new Date().toISOString().slice(0, 10),
      account.balance_note,
    ).subscribe({
      next: (response: ApiResponse<Account>) => {
        this.toastService.showToast(response, environment.toastType.Success, {});
        const updated = response.response;
        this.accounts.update(arr =>
          arr.map(acc => acc.id === updated.id ? updated : acc)
        );
      },
      error: (error) => {
        console.error('Error reconciling account:', error.error);
        this.toastService.showError(error);
      },
    });
  }

  updateAccount(account: Account): void {
    this.accountService.update(account.id!, account).subscribe({
      next: (response: ApiResponse<Account>) => {
        this.isLoading.set(false);
        this.toastService.showToast(response, environment.toastType.Success, {});
        const updated = response.response;
        this.accounts.update(arr =>
          arr.map(acc => acc.id === updated.id ? updated : acc)
        );
      },
      error: (error) => {
        console.error('Error updating account:', error.error);
        this.isLoading.set(false);
        this.toastService.showError(error);
      }
    });
  }

  createAccount(account: Account): void {
    this.accountService.create(account).subscribe({
      next: (response: ApiResponse<Account>) => {
        this.isLoading.set(false);
        this.toastService.showToast(response, environment.toastType.Success, {});
        this.accounts.update(arr => [...arr, response.response]);
      },
      error: (error) => {
        console.error('Error creating account:', error.error);
        this.isLoading.set(false);
        this.errorMessage.set('crud.create_account');
        this.toastService.showError(error);
      }
    });
  }

  openTransferDialog(): void {
    const accounts = this.accounts();
    const accountOptions = accounts.map(a => ({
      value: a.id!,
      label: `${a.name} (${a.balance ?? 0} ${a.currency || 'EUR'})`,
    }));

    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: 'accounts.transfer_dialog_title',
        description: 'accounts.transfer_dialog_help',
        fields: [
          {
            key: 'from_account_id',
            label: 'accounts.transfer_from',
            type: 'select',
            required: true,
            options: accountOptions,
          },
          {
            key: 'to_account_id',
            label: 'accounts.transfer_to',
            type: 'select',
            required: true,
            options: accountOptions,
          },
          {
            key: 'amount',
            label: 'accounts.transfer_amount',
            type: 'number',
            required: true,
            min: 0.01,
          },
          {
            key: 'date',
            label: 'accounts.transfer_date',
            type: 'date',
            required: true,
            defaultValue: new Date(),
          },
          {
            key: 'description',
            label: 'accounts.transfer_description',
            type: 'text',
            required: false,
          },
        ],
        initialData: {},
      },
    });

    dialogRef.afterClosed().subscribe(result => {
      if (!result) return;
      const payload = {
        from_account_id: result.from_account_id,
        to_account_id: result.to_account_id,
        amount: result.amount,
        date: result.date,
        description: result.description || null,
      };
      this.transferService.create(payload).subscribe({
        next: (response) => {
          this.toastService.showToast(response, environment.toastType.Success, {});
          this.loadInitialData();
        },
        error: (err) => this.toastService.showError(err),
      });
    });
  }

  openRecalculateDialog(): void {
    const accounts = this.accounts();
    const reconciled = accounts.filter(a => a.balance_reconciled);
    if (reconciled.length === 0) {
      this.toastService.error('accounts.no_reconciled_accounts');
      return;
    }

    const options = reconciled.map(a => ({
      value: a.id!,
      label: `${a.name} (${a.balance ?? 0} ${a.currency || 'EUR'})`,
    }));

    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: 'accounts.recalculate_dialog_title',
        description: 'accounts.recalculate_dialog_help',
        fields: [
          {
            key: 'account_id',
            label: 'accounts.account',
            type: 'select',
            required: true,
            options,
          },
        ],
        initialData: {},
      },
    });

    dialogRef.afterClosed().subscribe(result => {
      if (!result) return;
      this.accountService.recalculateBalance(result.account_id).subscribe({
        next: (response) => {
          this.toastService.showToast(response, environment.toastType.Success, {});
          this.loadInitialData();
        },
        error: (err) => this.toastService.showError(err),
      });
    });
  }

  private normalizeAccountPayload(account: Account): Account {
    const { user_id, users, ...rest } = account as any;
    return rest as Account;
  }
}