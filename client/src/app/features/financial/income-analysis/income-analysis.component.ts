import { CommonModule } from '@angular/common';
import { Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { ChartData, ChartOptions } from 'chart.js';
import { BaseChartDirective } from 'ng2-charts';
import { finalize, forkJoin, map } from 'rxjs';
import { IncomeBase } from '@incomes_models/IncomeBase';
import { IncomeCategoryBase } from '@incomes_models/IncomeCategoryBase';
import { SourceBase } from '@finance_models/SourceBase';
import { AccountBase } from '@finance_models/AccountBase';
import { IncomeService } from '@incomes_services/income.service';
import { IncomeCategoryService } from '@incomes_services/income-category.service';
import { SourceService } from '@finance_services/source.service';
import { AccountService } from '@finance_services/account.service';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { SearchableSelectComponent } from '@shared/searchable-select/searchable-select.component';

interface IncomeBreakdown {
  key: string;
  category: string;
  source: string;
  amount: number;
  count: number;
}

interface CurrencyMonth {
  currency: string;
  total: number;
  breakdown: IncomeBreakdown[];
}

interface IncomeMonth {
  key: string;
  date: Date;
  currencies: CurrencyMonth[];
}

interface CurrencyTotal {
  currency: string;
  total: number;
  count: number;
}

interface IncomeChart {
  currency: string;
  data: ChartData<'bar'>;
}

@Component({
  selector: 'app-income-analysis',
  standalone: true,
  imports: [CommonModule, RouterLink, TranslateModule, ...MATERIAL_IMPORTS, BaseChartDirective, SearchableSelectComponent],
  templateUrl: './income-analysis.component.html',
  styleUrl: './income-analysis.component.css',
})
export class IncomeAnalysisComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly translate = inject(TranslateService);
  private readonly incomeService = inject(IncomeService);
  private readonly categoryService = inject(IncomeCategoryService);
  private readonly sourceService = inject(SourceService);
  private readonly accountService = inject(AccountService);

  readonly today = new Date();
  readonly year = this.today.getFullYear();
  readonly loading = signal(true);
  readonly error = signal(false);
  readonly incomeMonths = signal<IncomeMonth[]>([]);
  readonly currencyTotals = signal<CurrencyTotal[]>([]);
  readonly chartAccounts = signal<AccountBase[]>([]);
  readonly chartIncomes = signal<IncomeBase[]>([]);
  readonly chartSources = signal<SourceBase[]>([]);
  readonly selectedAccount = signal<number | null>(null);
  readonly selectedChartYear = signal(this.year);
  readonly accountsLoading = signal(true);
  readonly accountsError = signal(false);

  private readonly language = toSignal(
    this.translate.onLangChange.pipe(map(event => event.lang)),
    { initialValue: this.translate.getCurrentLang() || 'es' }
  );

  readonly monthsNewestFirst = computed(() => [...this.incomeMonths()].reverse());
  readonly transactionCount = computed(() => this.currencyTotals().reduce((sum, total) => sum + total.count, 0));
  readonly hasIncome = computed(() => this.currencyTotals().length > 0);

  readonly chartYears = computed(() => {
    const years = new Set(this.chartIncomes().map(income => Number(income.date.slice(0, 4))));
    years.add(this.year);
    return [...years].sort((a, b) => b - a);
  });

  readonly accountOptions = computed(() => {
    const ids = new Set(this.chartIncomes().map(income => income.account_id));
    const accounts = new Map(this.chartAccounts().map(account => [account.id, account]));
    this.language();
    return [...ids].map(id => ({
      id,
      label: this.accountLabel(id, accounts.get(id)),
    })).sort((a, b) => a.label.localeCompare(b.label));
  });

  readonly accountFilterOptions = computed(() => [
    { id: null, label: this.translate.instant('income_analysis.all_accounts') },
    ...this.accountOptions(),
  ]);

  readonly chartsByCurrency = computed<IncomeChart[]>(() => {
    const selectedYear = this.selectedChartYear();
    const months = this.createMonths(selectedYear).map(date => ({
      date,
      key: `${selectedYear}-${String(date.getMonth() + 1).padStart(2, '0')}`,
    }));
    const selected = this.selectedAccount();
    const accounts = new Map(this.chartAccounts().map(account => [account.id, account]));
    const sources = new Map(this.chartSources().map(source => [source.id, source.name]));
    const groups = new Map<string, { accountId: number; sourceId: number; currency: string; amounts: Map<string, number> }>();
    this.language();

    for (const income of this.chartIncomes()) {
      if (!income.date.startsWith(`${selectedYear}-`)) continue;
      if (selected !== null && income.account_id !== selected) continue;
      const key = `${income.currency}:${income.account_id}:${income.source_id}`;
      const group = groups.get(key) ?? {
        accountId: income.account_id,
        sourceId: income.source_id,
        currency: income.currency,
        amounts: new Map<string, number>(),
      };
      const month = income.date.slice(0, 7);
      group.amounts.set(month, (group.amounts.get(month) ?? 0) + Number(income.amount));
      groups.set(key, group);
    }

    const colors = ['#4f5fdb', '#0c7d7a', '#a34896', '#b45309', '#1d4ed8', '#9f1239'];
    const entries = [...groups.values()].sort((a, b) =>
      a.accountId - b.accountId || a.sourceId - b.sourceId
    );
    return [...new Set(entries.map(group => group.currency))].sort().map(currency => ({
      currency,
      data: {
        labels: months.map(month => this.monthLabel(month.date)),
        datasets: entries.filter(group => group.currency === currency).map(group => ({
          label: `${this.accountLabel(group.accountId, accounts.get(group.accountId))} · ${
            sources.get(group.sourceId) ?? this.translate.instant('income_analysis.unknown_source')
          }`,
          data: months.map(month => group.amounts.get(month.key) ?? 0),
          backgroundColor: colors[entries.indexOf(group) % colors.length],
          borderRadius: 4,
        })),
      },
    }));
  });

  readonly chartOptions: ChartOptions<'bar'> = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { position: 'bottom' },
      tooltip: {
        callbacks: {
          label: context => `${context.dataset.label}: ${Number(context.parsed.y).toFixed(2)}`,
        },
      },
    },
    scales: {
      x: { stacked: true, grid: { display: false } },
      y: { stacked: true, beginAtZero: true },
    },
  };

  ngOnInit(): void {
    this.loadData();
    this.loadAccounts();
  }

  setSelectedAccount(value: unknown): void {
    this.selectedAccount.set(typeof value === 'number' ? value : null);
  }

  setSelectedChartYear(value: unknown): void {
    this.selectedChartYear.set(typeof value === 'number' ? value : this.year);
  }

  loadAccounts(): void {
    this.accountsLoading.set(true);
    this.accountsError.set(false);
    this.accountService.getAll().pipe(
      takeUntilDestroyed(this.destroyRef),
      finalize(() => this.accountsLoading.set(false)),
    ).subscribe({
      next: response => this.chartAccounts.set(response.response),
      error: () => this.accountsError.set(true),
    });
  }

  private accountLabel(id: number, account: AccountBase | undefined): string {
    if (!account) return this.translate.instant('income_analysis.unknown_account', { id });
    const owners = account.users?.map(user => user.name).join(', ');
    return owners ? `${owners} · ${account.name}` : account.name;
  }

  monthLabel(date: Date): string {
    const locale = this.language().startsWith('es') ? 'es-ES' : 'en-US';
    return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' }).format(date);
  }

  loadData(): void {
    this.loading.set(true);
    this.error.set(false);

    forkJoin({
      incomes: this.incomeService.getAllForAnalysis(),
      categories: this.categoryService.getAll(),
      sources: this.sourceService.getAll(),
    }).pipe(
      takeUntilDestroyed(this.destroyRef),
      finalize(() => this.loading.set(false)),
    ).subscribe({
      next: ({ incomes, categories, sources }) => {
        this.chartIncomes.set(incomes.filter(income => income.date <= this.formatDate(this.today)));
        this.chartSources.set(sources.response);
        this.aggregateIncomes(
          incomes,
          categories.response ?? [],
          sources.response ?? [],
        );
      },
      error: () => this.error.set(true),
    });
  }

  private aggregateIncomes(
    incomes: IncomeBase[],
    categories: IncomeCategoryBase[],
    sources: SourceBase[],
  ): void {
    const categoryNames = new Map<number | undefined, string>(
      categories.map(category => [category.id, category.name] as const)
    );
    const sourceNames = new Map<number | undefined, string>(
      sources.map(source => [source.id, source.name] as const)
    );
    const byMonth = new Map<string, Map<string, Map<string, IncomeBreakdown>>>();
    const totals = new Map<string, CurrencyTotal>();
    const firstDay = `${this.year}-01-01`;
    const lastDay = this.formatDate(this.today);

    for (const income of incomes) {
      if (income.date < firstDay || income.date > lastDay) {
        continue;
      }

      const monthKey = income.date.slice(0, 7);
      const currency = income.currency;
      const category = categoryNames.get(income.category_id)
        ?? this.translate.instant('income_analysis.unknown_category');
      const source = sourceNames.get(income.source_id)
        ?? this.translate.instant('income_analysis.unknown_source');
      let currencies = byMonth.get(monthKey);
      if (!currencies) {
        currencies = new Map();
        byMonth.set(monthKey, currencies);
      }
      let breakdown = currencies.get(currency);
      if (!breakdown) {
        breakdown = new Map();
        currencies.set(currency, breakdown);
      }

      const rowKey = `${income.category_id}:${income.source_id}`;
      const row = breakdown.get(rowKey) ?? {
        key: rowKey,
        category,
        source,
        amount: 0,
        count: 0,
      };
      row.amount += income.amount;
      row.count += 1;
      breakdown.set(rowKey, row);

      const total = totals.get(currency) ?? { currency, total: 0, count: 0 };
      total.total += income.amount;
      total.count += 1;
      totals.set(currency, total);
    }

    this.currencyTotals.set([...totals.values()].sort((a, b) => a.currency.localeCompare(b.currency)));
    this.incomeMonths.set(this.createMonths().map(date => {
      const monthKey = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
      const currencies = byMonth.get(monthKey);
      return {
        key: monthKey,
        date,
        currencies: currencies
          ? [...currencies.entries()].map(([currency, rows]) => ({
            currency,
            total: [...rows.values()].reduce((sum, row) => sum + row.amount, 0),
            breakdown: [...rows.values()].sort((a, b) => b.amount - a.amount),
          })).sort((a, b) => a.currency.localeCompare(b.currency))
          : [],
      };
    }));
  }

  private createMonths(year = this.year): Date[] {
    const count = year === this.year ? this.today.getMonth() + 1 : 12;
    return Array.from({ length: count }, (_, month) => new Date(year, month, 1));
  }

  private formatDate(date: Date): string {
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${date.getFullYear()}-${month}-${day}`;
  }
}
