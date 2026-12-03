import { CommonModule } from '@angular/common';
import { Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { ChartData, ChartOptions } from 'chart.js';
import { BaseChartDirective } from 'ng2-charts';
import { finalize, forkJoin, map } from 'rxjs';
import { SummaryResponse, SummaryService, TotalByCategory } from '@app/services/summary.service';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';

interface MonthPeriod {
  key: string;
  start: Date;
  end: Date;
}

interface MonthlySummary {
  key: string;
  start: Date;
  income: number;
  expense: number;
  net: number;
  categories: TotalByCategory[];
}

@Component({
  selector: 'app-expense-income-summary',
  standalone: true,
  imports: [CommonModule, RouterLink, TranslateModule, ...MATERIAL_IMPORTS, BaseChartDirective],
  templateUrl: './expense-income-summary.component.html',
  styleUrl: './expense-income-summary.component.css',
})
export class ExpenseIncomeSummaryComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly translate = inject(TranslateService);
  private readonly summaryService = inject(SummaryService);

  readonly today = new Date();
  readonly year = this.today.getFullYear();
  readonly monthPeriods = this.createMonthPeriods();
  readonly monthlySummaries = signal<MonthlySummary[]>([]);
  readonly loading = signal(true);
  readonly error = signal(false);

  private readonly language = toSignal(
    this.translate.onLangChange.pipe(map(event => event.lang)),
    { initialValue: this.translate.getCurrentLang() || 'es' }
  );

  private readonly chartLabels = computed(() => {
    this.language();
    return {
      income: this.translate.instant('expense_income_summary.income'),
      expenses: this.translate.instant('expense_income_summary.expenses'),
    };
  });

  readonly newestFirst = computed(() => [...this.monthlySummaries()].reverse());
  readonly yearIncome = computed(() => this.monthlySummaries().reduce((sum, month) => sum + month.income, 0));
  readonly yearExpenses = computed(() => this.monthlySummaries().reduce((sum, month) => sum + month.expense, 0));
  readonly yearNet = computed(() => this.monthlySummaries().reduce((sum, month) => sum + month.net, 0));
  readonly hasCashflow = computed(() =>
    this.monthlySummaries().some(month => month.income !== 0 || month.expense !== 0 || month.categories.length > 0)
  );

  readonly monthlyCashflowData = computed<ChartData<'bar'>>(() => ({
    labels: this.monthlySummaries().map(month => this.monthLabel(month.start)),
    datasets: [
      {
        label: this.chartLabels().income,
        data: this.monthlySummaries().map(month => month.income),
        backgroundColor: '#4f5fdb',
        borderRadius: 6,
      },
      {
        label: this.chartLabels().expenses,
        data: this.monthlySummaries().map(month => month.expense),
        backgroundColor: '#f97373',
        borderRadius: 6,
      },
    ],
  }));

  readonly chartOptions: ChartOptions<'bar'> = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { position: 'bottom' },
      tooltip: {
        callbacks: {
          label: context => `${context.dataset.label}: ${Number(context.parsed.y).toFixed(2)} €`,
        },
      },
    },
    scales: {
      x: { grid: { display: false } },
      y: { beginAtZero: true, ticks: { callback: value => `${value} €` } },
    },
  };

  ngOnInit(): void {
    this.loadMonthlySummaries();
  }

  monthLabel(date: Date): string {
    const locale = this.language().startsWith('es') ? 'es-ES' : 'en-US';
    return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' }).format(date);
  }

  loadMonthlySummaries(): void {
    this.loading.set(true);
    this.error.set(false);

    forkJoin(this.monthPeriods.map(period =>
      this.summaryService.getSummary(this.formatDate(period.start), this.formatDate(period.end))
    )).pipe(
      takeUntilDestroyed(this.destroyRef),
      finalize(() => this.loading.set(false)),
    ).subscribe({
      next: responses => {
        this.monthlySummaries.set(responses.map((response, index) => {
          const summary: SummaryResponse = response.response;
          const period = this.monthPeriods[index];
          return {
            key: period.key,
            start: period.start,
            income: summary.income_vs_expense.total_income,
            expense: summary.income_vs_expense.total_expense,
            net: summary.income_vs_expense.net,
            categories: summary.totals_by_category
              .filter(category => category.type === 'expense' || category.type === 'income')
              .sort((a, b) => b.total - a.total),
          };
        }));
      },
      error: () => this.error.set(true),
    });
  }

  private createMonthPeriods(): MonthPeriod[] {
    return Array.from({ length: this.today.getMonth() + 1 }, (_, index) => {
      const start = new Date(this.year, index, 1);
      const monthEnd = new Date(this.year, index + 1, 0);
      return {
        key: `${this.year}-${String(index + 1).padStart(2, '0')}`,
        start,
        end: monthEnd > this.today ? this.today : monthEnd,
      };
    });
  }

  private formatDate(date: Date): string {
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${date.getFullYear()}-${month}-${day}`;
  }
}
