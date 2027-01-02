import { Component, OnInit, DestroyRef, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { CommonModule } from '@angular/common';
import { firstValueFrom } from 'rxjs';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import * as XLSX from 'xlsx';

import { ExpenseCategoryBase } from '@expenses_models/ExpenseCategoryBase';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { SourceBase as Source } from '@finance_models/SourceBase';
import { CardBase as Card } from '@cards_models/CardBase';
import { AccountService } from '@finance_services/account.service';
import { SourceService } from '@finance_services/source.service';
import { ExpenseCategoryService } from '@app/services/expenses/expense-category.service';
import { IncomeCategoryBase } from '@incomes_models/IncomeCategoryBase';
import { IncomeCategoryService } from '@incomes_services/income-category.service';
import { InvestmentBase as Investment } from '@investments_models/InvestmentBase';
import { InvestmentService } from '@app/services/investments/investment.service';
import { isDividendCategoryName, isTransferCategoryName } from '../import-category.utils';
import { UtilsService } from '@utils/utils.service';
import { RuleCategorizerService } from '@import_services/rule-categorizer.service';
import { ExcelParserService } from '@import_services/excel-parser.service';
import { ToastService } from '@core_services/toast.service';
import { TransactionImportService } from '@app/services/import/transaction-import.service';
import { CardService } from '@app/services/cards/cards.service';
import { ImportProfilesService, ImportOriginsService } from '@import_services/import-profiles.service';
import { BankService } from '@finance_services/bank.service';
import { BankBase as Bank } from '@finance_models/BankBase';
import { AuthService } from '@app/services/auth/auth.service';
import { UserService } from '@app/services/users/user.service';
import { CategoryRuleService } from '@app/services/rules/category-rule.service';

import { ImportTransaction } from '@import_models/import-transaction.model';
import { ImportOriginBase as ImportOrigin } from '@app/models/import/import-originBase';
import { ImportProfileBase as ImportProfile } from '@app/models/import/import-profileBase';
import { ImportPreviewComponent } from '../preview/import-preview/import-preview.component';

import { TranslateModule } from '@ngx-translate/core';
import { MATERIAL_IMPORTS } from '@utils/material.imports';
import { FormsModule } from '@angular/forms';
import { CurrencyEnum } from '@app/core/const/Currency.enum';
import { SearchableSelectComponent } from '@shared/searchable-select/searchable-select.component';

/**
 * Excel import screen (parent): destination selection (origin/profile →
 * bank/account/card/user), file parsing, titular detection and backend
 * categorization. The review table lives in ImportPreviewComponent.
 */
@Component({
  selector: 'app-excel-import',
  standalone: true,
  imports: [CommonModule, TranslateModule, ...MATERIAL_IMPORTS, MatProgressBarModule, FormsModule, ImportPreviewComponent, SearchableSelectComponent],
  templateUrl: './excel-import.component.html',
  styleUrl: './excel-import.component.scss',
})
export class ExcelImportComponent implements OnInit {
  banks: Bank[] = [];
  accounts: Account[] = [];
  filteredAccounts: Account[] = [];
  sources: Source[] = [];
  cards: Card[] = [];
  investments: Investment[] = [];
  selectedCard: Card | null = null;
  importOrigins: ImportOrigin[] = [];
  importProfiles: ImportProfile[] = [];
  filteredProfiles: ImportProfile[] = [];
  selectedOrigin: ImportOrigin | null = null;
  users: any[] = [];
  accountUsers: any[] = [];
  selectedUserId: number | null = null;

  selectedBank: Bank | null = null;

  selectedAccount: Account | null = null;

  /**
   * Balance snapshot of the destination account, shown in the balance card.
   * `balanceBeforeImport` is a TEMPORARY value captured when the account is
   * picked: it keeps what the account had BEFORE the import so the card can
   * show old → new once the import finishes. `balanceAfterImport` stays null
   * until the balance is refreshed after a successful import.
   */
  balanceBeforeImport: number | null = null;
  balanceAfterImport: number | null = null;
  isRefreshingBalance = false;

  /** Counts from the last completed import, shown under the balance comparison. */
  lastImportSummary: { inserted: number; duplicates: number } | null = null;

  selectedProfile: ImportProfile | null = null;

  transactions: ImportTransaction[] = [];

  expenseCategories: ExpenseCategoryBase[] = [];
  incomeCategories: IncomeCategoryBase[] = [];
  isClassifying = false;
  isImporting = false;  // Nuevo: loader para importación

  private destroyRef = inject(DestroyRef);

  constructor(
    private bankService: BankService,
    private toastService: ToastService,
    private incomeCategoryService: IncomeCategoryService,
    private expenseCategoryService: ExpenseCategoryService,
    private ruleCategorizerService: RuleCategorizerService,
    private excelParser: ExcelParserService,
    private utilsService: UtilsService,
    private transactionImportService: TransactionImportService,
    private accountService: AccountService,
    private sourceService: SourceService,
    private cardService: CardService,
    private importOriginsService: ImportOriginsService,
    private importProfilesService: ImportProfilesService,
    private authService: AuthService,
    private userService: UserService,
    private categoryRuleService: CategoryRuleService,
    private investmentService: InvestmentService,
  ) { }
  ngOnInit(): void {
    this.bankService.getBanks().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        this.banks = res.response;
      },
      error: (error) => {
        this.toastService.showError(error, 'ERROR_LOAD_BANKS');
      },
    });

    this.accountService.getAll().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        this.accounts = res.response;
      },
      error: (error) => {
        this.toastService.showError(error, 'ERROR_LOAD_ACCOUNTS');
      },
    });

    this.sourceService.getAll().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        this.sources = res.response;
      },
      error: (error) => {
        this.toastService.showError(error, 'ERROR_LOAD_SOURCES');
      },
    });

    this.userService.getUsers().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        this.users = res.response ?? [];
      },
      error: (error) => {
        this.toastService.showError(error, 'crud.load_users');
      },
    });

    this.incomeCategoryService.getAll().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        this.incomeCategories = res.response;
      },
      error: (error) => {
        this.toastService.showError(error, 'ERROR_LOAD_INCOMES_CATEGORIES');
      },
    });
    this.expenseCategoryService.getAll().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        this.expenseCategories = res.response;
      },
      error: (error) => {
        this.toastService.showError(error, 'ERROR_LOAD_EXPENSES_CATEGORIES');
      },
    });
    this.cardService.getAll().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        this.cards = res.response;
      },
      error: (error) => {
        this.toastService.showError(error, 'ERROR_LOAD_CARDS');
      },
    });
    this.investmentService.getAll().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        this.investments = res.response ?? [];
      },
      error: (error) => {
        this.toastService.showError(error, 'excel_import.load_investments_error');
      },
    });
    this.importOriginsService.getOrigins().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        this.importOrigins = (res.response ?? []).filter((origin) => origin.active !== false);
      },
      error: (error) => {
        this.toastService.showError(error, 'excel_import.load_origins_error');
      },
    });
    this.importProfilesService.getProfiles().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        this.importProfiles = (res.response ?? []).filter((profile) => profile.active !== false);
      },
      error: (error) => {
        this.toastService.showError(error, 'excel_import.load_profiles_error');
      },
    });
  }

  // ── Destination selection ──

  onBankSelected(bankId: number) {
    const id = Number(bankId);
    const bank = this.banks.find((b) => b.id === id);
    if (!bank) {
      console.warn('Bank not found');
      this.toastService.error('BANK.NOT_FOUND');
      return;
    }
    this.selectedBank = bank;
    this.filterAccountsByBank(bank.id);
    // Keep the selected card (and its account) when the bank still matches it
    // (e.g. the bank was auto-selected by the card and re-picked manually).
    if (this.selectedCard) {
      const cardAccount = this.accounts.find((a) => a.id === this.selectedCard!.account_id);
      if (cardAccount && cardAccount.bank_id === bank.id) {
        this.applyAccountSelection(cardAccount);
        return;
      }
      this.selectedCard = null;
    }
    this.selectedAccount = null;
    this.resetBalanceSnapshot();
  }

  onOriginSelected(originId: number | null) {
    const id = Number(originId);
    if (!originId || Number.isNaN(id)) {
      this.selectedOrigin = null;
      this.filteredProfiles = [];
      this.selectedProfile = null;
      return;
    }

    this.selectedOrigin = this.importOrigins.find((origin) => origin.id === id) ?? null;
    this.filteredProfiles = this.importProfiles.filter((profile) => profile.origin_id === id);
    this.selectedProfile = null;
  }

  onProfileSelected(profileId: number | null) {
    const id = Number(profileId);
    if (!profileId || Number.isNaN(id)) {
      this.selectedProfile = null;
      return;
    }
    this.selectedProfile = this.filteredProfiles.find((profile) => profile.id === id) ?? null;
  }

  onCardSelected(card: Card | null) {
    this.selectedCard = card;
    if (!card?.account_id) {
      return;
    }
    // A card knows its account (e.g. Pass cards settle into an ING account):
    // auto-select bank + account from the card so the user doesn't have to.
    const account = this.accounts.find((a) => a.id === card.account_id);
    if (!account) {
      console.warn('Card account not found', card.account_id);
      return;
    }
    this.selectedBank = this.banks.find((b) => b.id === account.bank_id) ?? null;
    this.filterAccountsByBank(account.bank_id);
    this.applyAccountSelection(account);
  }

  onAccountSelected(accountId: number) {
    const id = Number(accountId);
    const account = this.filteredAccounts.find((a) => a.id === id);
    if (!account) {
      console.warn('Account not found for selected bank');
      return;
    }
    // Keep the selected card only if it belongs to the chosen account.
    if (this.selectedCard && this.selectedCard.account_id !== account.id) {
      this.selectedCard = null;
    }
    this.applyAccountSelection(account);
  }

  private applyAccountSelection(account: Account) {
    this.selectedAccount = account;
    this.captureBalanceSnapshot(account);
    this.accountUsers = account.users || [];
    const currentUserId = this.authService.getUserId();
    const defaultUser =
      this.users.find((u) => u.id === currentUserId) ??
      this.accountUsers.find((u) => u.id === currentUserId) ??
      this.accountUsers[0] ??
      this.users.find((u) => !String(u.name ?? '').toLowerCase().startsWith('admin')) ??
      null;
    this.selectedUserId = defaultUser?.id ?? null;
    this.transactions.forEach((t) => {
      t.account_id = account.id;
      t.suggestedAccountId = account.id;
      t.user_id = this.selectedUserId;
    });
  }

  onUserSelected(userId: number | null) {
    this.selectedUserId = userId;
    this.transactions.forEach((t) => {
      t.user_id = userId;
    });
  }

  selectOriginOption(value: unknown): void {
    this.onOriginSelected(this.numberOrNull(value));
  }

  selectProfileOption(value: unknown): void {
    this.onProfileSelected(this.numberOrNull(value));
  }

  selectCardOption(value: unknown): void {
    const id = this.numberOrNull(value);
    this.onCardSelected(id === null ? null : this.cards.find(card => card.id === id) ?? null);
  }

  selectBankOption(value: unknown): void {
    const id = this.numberOrNull(value);
    if (id === null) {
      this.selectedBank = null;
      this.filteredAccounts = [];
      this.selectedAccount = null;
      this.resetBalanceSnapshot();
      return;
    }
    this.onBankSelected(id);
  }

  selectAccountOption(value: unknown): void {
    const id = this.numberOrNull(value);
    if (id === null) {
      this.selectedAccount = null;
      this.resetBalanceSnapshot();
      return;
    }
    this.onAccountSelected(id);
  }

  selectUserOption(value: unknown): void {
    this.onUserSelected(this.numberOrNull(value));
  }

  userSelectOptions(): Array<Record<string, unknown> & { id: number; fullName: string }> {
    return this.users.map(user => ({
      ...user,
      id: user.id,
      fullName: `${user.name ?? ''} ${user.surname1 ?? ''}`.trim(),
    }));
  }

  private numberOrNull(value: unknown): number | null {
    const parsed = Number(value);
    return value !== null && value !== undefined && Number.isFinite(parsed) ? parsed : null;
  }

  private filterAccountsByBank(bankId: number): void {
    this.filteredAccounts = this.accounts.filter((a) => a.bank_id === bankId);
  }

  /**
   * Match a holder name read from the file metadata against the users table
   * (accent-insensitive, either direction containment).
   */
  private matchUser(titular: string): any | null {
    const needle = this.utilsService.normalize(titular).replace(/\s+/g, ' ').trim();
    if (!needle) return null;
    return (
      this.users.find((u) => {
        const name = this.utilsService.normalize(String(u.name ?? '')).trim();
        const full = this.utilsService
          .normalize(`${u.name ?? ''} ${u.surname1 ?? ''} ${u.surname2 ?? ''}`)
          .replace(/\s+/g, ' ')
          .trim();
        return name.length > 2 && (needle.includes(name) || needle.includes(full) || full.includes(needle));
      }) ?? null
    );
  }

  // ── File parsing + categorization ──

  async onFileChange(event: Event) {
    if (!this.selectedProfile) {
      console.warn(
        'Import profile not found for bank',
        this.selectedBank?.name,
      );
      this.toastService.error('BANK.PROFILE_NOT_FOUND');
      return;
    }

    const input = event.target as HTMLInputElement;

    if (!input.files?.length) return;

    const file = input.files[0];
    const isCsv = file.name.toLowerCase().endsWith('.csv');

    const reader = new FileReader();

    reader.onload = async (e: any) => {
      const workbook = XLSX.read(e.target.result, {
        type: isCsv ? 'string' : 'binary',
      });

      const sheetName = workbook.SheetNames[0];
      const sheet = workbook.Sheets[sheetName];

      const rows: any[][] = XLSX.utils.sheet_to_json(sheet, {
        header: 1,
        raw: false,
      });

      const parsed = this.excelParser.parse(rows, this.selectedProfile!, {
        selectedAccount: this.selectedAccount,
        selectedCard: this.selectedCard,
        selectedUserId: this.selectedUserId,
      });

      if (!parsed) {
        console.error('Column detection failed', this.excelHeaders);
        this.toastService.error('excel_import.invalid_format');
        return;
      }

      const tempTransactions: ImportTransaction[] = parsed.transactions;
      const droppedRows = parsed.dataRows.length - tempTransactions.length;
      if (droppedRows > 0) {
        this.toastService.warning('excel_import.dropped_rows', { count: droppedRows });
      }

      // Titular detection: match the holder name from the file metadata
      // (e.g. Pass row 3 "Nombre Apellidos") against the users table and
      // preselect it for every row.
      if (parsed.titularName) {
        const titularUser = this.matchUser(parsed.titularName);
        if (titularUser?.id) {
          this.selectedUserId = titularUser.id;
          tempTransactions.forEach((t) => (t.user_id = titularUser.id));
          this.toastService.success('excel_import.holder_found', {
            name: `${titularUser.name} ${titularUser.surname1 ?? ''}`.trim(),
          });
        } else {
          this.toastService.warning('excel_import.holder_unmatched', { name: parsed.titularName });
        }
      }

      // Categorize with the same backend engine the import uses. The linear
      // indicator stays indeterminate because the batch API returns only when
      // every transaction has finished; showing a percentage would be misleading.
      const hasTransactionsToCategorize = tempTransactions.some(
        transaction =>
          transaction.ignore_in_analysis !== true &&
          !this.isTransferDescription(transaction.description),
      );
      const classificationIndicatorTimer = hasTransactionsToCategorize
        ? setTimeout(() => this.isClassifying = true, 300)
        : null;
      let categorized: ImportTransaction[];
      try {
        categorized = await this.categorizeTransactions(tempTransactions);
      } catch (error) {
        console.error('Could not categorize imported transactions', error);
        this.toastService.showError(error, 'excel_import.categorization_failed');
        return;
      } finally {
        if (classificationIndicatorTimer) {
          clearTimeout(classificationIndicatorTimer);
        }
        this.isClassifying = false;
      }

      // ── Detect transfers by description ──
      // A transfer is a distinct movement type, not an income or expense.
      for (const t of categorized) {
        if (t.ignore_in_analysis === true) {
          continue;
        }
        const isTransfer = this.isTransferDescription(t.description);
        const isTraspasosCategory = isTransferCategoryName(t.suggestedCategoryName);

        if (isTransfer || isTraspasosCategory) {
          t.suggestedCategoryId = null;
          t.suggestedCategoryName = null;
          t.selected = false;
          t.transfer_direction = t.amount < 0 ? 'out' : 'in';
          // Leave ignore_in_analysis as false so the row appears in the preview;
          // user will pick counterparty account in the "transferCounterparty" column.
        }
      }

      const uncategorized = categorized.filter(
        t => t.ignore_in_analysis !== true &&
          !t.suggestedCategoryId &&
          t.transfer_direction == null &&
          !t.transfer_counterparty_account_id,
      );
      if (uncategorized.length > 0) {
        this.toastService.warning('excel_import.uncategorized_rows', { count: uncategorized.length });
      }

      // Reconciliation: flag rows that break the statement's balance chain.
      if (this.excelParser.shouldReconcileBalance(this.selectedProfile!)) {
        const mismatches = this.excelParser.validateBalanceChain(categorized);
        if (mismatches > 0) {
          this.toastService.warning('excel_import.balance_mismatches', { count: mismatches });
        }
      } else {
        categorized.forEach(transaction => {
          transaction.balanceMismatch = false;
        });
      }

      this.transactions = categorized;
      this.isClassifying = false;
    };

    if (isCsv) {
      reader.readAsText(file);
    } else {
      reader.readAsBinaryString(file);
    }
  }

  excelHeaders: string[] = [];
  excelRows: any[] = [];

  /**
   * Categorize parsed transactions via the backend batch endpoint
   * (same rule engine as the import: category + source + ignore flag).
   * Falls back to the local rule cache when the endpoint fails.
   */
  private async categorizeTransactions(temp: ImportTransaction[]): Promise<ImportTransaction[]> {
    const itemsToCategorize = temp.filter(
      t => t.ignore_in_analysis !== true && !this.isTransferDescription(t.description),
    );
    const items = itemsToCategorize.map((t) => ({
      description: String(t.description ?? ''),
      type: t.amount < 0 ? ('expense' as const) : ('income' as const),
    }));
    if (items.length === 0) {
      return temp;
    }
    try {
      const results = await firstValueFrom(this.categoryRuleService.categorizeBatch(items));
      itemsToCategorize.forEach((t, i) => {
        const r = results[i];
        if (!r || t.ignore_in_analysis === true) return;
        t.suggestedCategoryId = r.category_id ?? null;
        const match = (t.amount < 0 ? this.expenseCategories : this.incomeCategories)
          .find((c) => c.id === r.category_id);
        t.suggestedCategoryName = match?.name ?? null;
        if (r.source_id) {
          t.source_id = r.source_id;
        }
        t.ignore_in_analysis = Boolean(t.ignore_in_analysis) || !!r.ignore_in_analysis;
        if (t.ignore_in_analysis) {
          t.selected = false;
        }
      });
      return temp;
    } catch (err) {
      console.warn('Backend categorization unavailable, using local rules', err);
      await this.ruleCategorizerService.refreshRules();
      this.ruleCategorizerService.categorize(
        itemsToCategorize,
        this.incomeCategories,
        this.expenseCategories,
      );
      return temp;
    }
  }

  private isTransferDescription(description: string | null | undefined): boolean {
    const normalized = this.utilsService.normalize(String(description ?? ''));
    return /\b(traspasos?|transferencias?)\b/.test(normalized);
  }


  // ── Import ──

  confirmImport() {
    const transferTransactions = this.transactions.filter(
      transaction =>
        transaction.ignore_in_analysis !== true &&
        transaction.transfer_direction != null,
    );
    const missingTransferAccounts = transferTransactions.filter(
      transaction => !(transaction.account_id ?? transaction.suggestedAccountId ?? this.selectedAccount?.id),
    );
    if (missingTransferAccounts.length > 0) {
      this.toastService.warning('excel_import.transfer_account_required', {
        count: missingTransferAccounts.length,
      });
      return;
    }

    const missingTransferCounterparties = transferTransactions.filter(
      transaction => transaction.transfer_counterparty_account_id == null,
    );
    if (missingTransferCounterparties.length > 0) {
      this.toastService.warning('excel_import.transfer_counterparty_required', {
        count: missingTransferCounterparties.length,
      });
      return;
    }

    // Only process transactions marked as importable (selected: true)
    const importable = this.transactions.filter(
      t => t.ignore_in_analysis !== true && t.selected && t.transfer_direction == null,
    );
    const transferRows = transferTransactions;
    if (!importable.length && !transferRows.length) {
      this.toastService.warning('excel_import.nothing_selected');
      return;
    }

    const dividendsMissingProduct = importable.filter(
      transaction => this.isDividendIncome(transaction) && transaction.investment_id == null,
    );
    if (dividendsMissingProduct.length > 0) {
      this.toastService.warning('excel_import.dividend_product_required', {
        count: dividendsMissingProduct.length,
      });
      return;
    }

    const invalidDividendAmounts = importable.filter(
      transaction => this.isDividendIncome(transaction) && transaction.amount <= 0,
    );
    if (invalidDividendAmounts.length > 0) {
      this.toastService.warning('excel_import.dividend_amount_positive', {
        count: invalidDividendAmounts.length,
      });
      return;
    }

    // Only include transactions that have a category assigned
    const validTransactions = importable.filter((t) => t.suggestedCategoryId);
    const excludedNoCategory = importable.length - validTransactions.length;
    if (!validTransactions.length && !transferRows.length) {
      this.toastService.warning('excel_import.no_categories');
      return;
    }
    const missingSources = validTransactions.filter((transaction) => transaction.source_id == null);
    if (missingSources.length > 0) {
      this.toastService.warning('excel_import.source_required', {
        count: missingSources.length,
      });
      return;
    }

    const expenses = [
      ...validTransactions.filter((t) => t.amount < 0),
      ...transferRows.filter((t) => t.amount < 0),
    ];
    const incomes = [
      ...validTransactions.filter((t) => t.amount >= 0),
      ...transferRows.filter((t) => t.amount >= 0),
    ];

    const expensesDraftPayload = expenses.map((t) => ({
      name: String(t.description).trim().slice(0, 255),
      description: String(t.description).trim(),
      amount: Math.abs(Number(t.amount)),
      date: t.date,
      category_id: t.suggestedCategoryId,
      source_id: t.source_id,
      account_id: t.account_id ?? this.selectedAccount?.id,
      card_id: t.card_id ?? this.selectedCard?.id ?? null,
      ignore_in_analysis: t.ignore_in_analysis ?? false,
      transaction_type: t.transfer_direction != null
        ? 'transfer'
        : t.amount < 0 ? 'expense' : 'income',
      transfer_counterparty_account_id: t.transfer_counterparty_account_id ?? null,
      currency: t.currency ?? CurrencyEnum.EUR,
      user_id: t.user_id ?? this.selectedUserId,
    }));

    const incomesDraftPayload = incomes.map((t) => ({
      name: String(t.description).trim().slice(0, 255),
      description: String(t.description).trim(),
      amount: Number(t.amount),
      date: t.date,
      category_id: t.suggestedCategoryId,
      source_id: t.source_id,
      account_id: t.account_id ?? this.selectedAccount?.id,
      ignore_in_analysis: t.ignore_in_analysis ?? false,
      transaction_type: t.transfer_direction != null
        ? 'transfer'
        : t.amount < 0 ? 'expense' : 'income',
      transfer_counterparty_account_id: t.transfer_counterparty_account_id ?? null,
      currency: t.currency ?? CurrencyEnum.EUR,
      user_id: t.user_id ?? this.selectedUserId,
      investment_id: this.isDividendIncome(t)
        ? t.investment_id ?? null
        : null,
    }));

    const payload = {
      expenses: expensesDraftPayload,
      incomes: incomesDraftPayload
    };

    this.transactionImportService.importAtomic(payload).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        const inserted = res.response?.inserted ?? (res.response?.expenses_created ?? 0) + (res.response?.incomes_created ?? 0);
        const duplicates = res.response?.duplicates ?? 0;
        this.lastImportSummary = { inserted, duplicates };

        if (excludedNoCategory > 0) {
          this.toastService.warning('excel_import.partial_success', { inserted, duplicates, excluded: excludedNoCategory });
        } else {
          this.toastService.success('excel_import.completed', { inserted, duplicates });
        }

        this.transactions = [];
        this.excelRows = [];
        this.refreshDestinationBalance();
      },
      error: (err) => {
        console.error('Error importing atomic transactions:', err);
        this.toastService.showError(err, 'excel_import.failed');
      }
    });
  }

  private isDividendIncome(transaction: ImportTransaction): boolean {
    if (transaction.amount < 0) {
      return false;
    }
    const category = this.incomeCategories.find(
      (item) => item.id === transaction.suggestedCategoryId,
    );
    return isDividendCategoryName(transaction.suggestedCategoryName ?? category?.name);
  }

  // ── Destination balance snapshot ──

  /**
   * Capture the account's current balance when it is picked. The value lives
   * in `balanceBeforeImport` (temporary, display-only) so after the import
   * the card can show what the account had before and what it has now.
   */
  private captureBalanceSnapshot(account: Account): void {
    this.balanceBeforeImport = account.balance ?? null;
    this.balanceAfterImport = null;
    this.isRefreshingBalance = false;
    this.lastImportSummary = null;
  }

  private resetBalanceSnapshot(): void {
    this.balanceBeforeImport = null;
    this.balanceAfterImport = null;
    this.isRefreshingBalance = false;
    this.lastImportSummary = null;
  }

  /** Balance change produced by the import (new − old). Null until refreshed. */
  get importBalanceDelta(): number | null {
    if (this.balanceAfterImport == null || this.balanceBeforeImport == null) {
      return null;
    }
    return Number(this.balanceAfterImport) - Number(this.balanceBeforeImport);
  }

  /** Signed, localized delta label for the card chip (e.g. "+1.000,00 €"). */
  get importBalanceDeltaLabel(): string | null {
    const delta = this.importBalanceDelta;
    if (delta == null) return null;
    const sign = delta > 0 ? '+' : delta < 0 ? '−' : '';
    return `${sign}${this.formatBalance(Math.abs(delta))}`;
  }

  formatBalance(value: number | null | undefined): string {
    if (value == null || Number.isNaN(Number(value))) return '—';
    return new Intl.NumberFormat('es-ES', {
      style: 'currency',
      currency: this.selectedAccount?.currency || 'EUR',
      maximumFractionDigits: 2,
    }).format(Number(value));
  }

  /**
   * After a successful import the backend has already recalculated the
   * account balance in the same transaction, so re-fetching the account
   * returns the post-import balance. The pre-import value is kept in
   * `balanceBeforeImport` so the card shows old → new.
   */
  private refreshDestinationBalance(): void {
    const accountId = this.selectedAccount?.id;
    if (accountId == null) {
      return;
    }
    this.isRefreshingBalance = true;
    this.accountService.getById(accountId).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res) => {
        const fresh = res.response;
        if (fresh?.id != null) {
          // Mutate the cached account so every list pointing at it
          // (accounts, filteredAccounts, selectedAccount) shows the new
          // balance without re-fetching everything.
          const cached = this.accounts.find((a) => a.id === fresh.id);
          if (cached) {
            if (fresh.balance != null) {
              cached.balance = fresh.balance;
            }
            if (fresh.balance_date != null) {
              cached.balance_date = fresh.balance_date;
            }
          }
          this.balanceAfterImport = fresh.balance ?? this.balanceBeforeImport;
        }
        this.isRefreshingBalance = false;
      },
      error: (error) => {
        console.warn('Could not refresh the account balance after import', error);
        this.isRefreshingBalance = false;
        this.toastService.error('excel_import.balance_refresh_error');
      },
    });
  }
}
