import { Component, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { AppTranslateService } from '@app/utils/app-translate.service';
import { LanguageBase as Language } from '@core_models/LanguageBase';
import { TranslateModule } from '@ngx-translate/core';
import { SummaryService, SummaryResponse } from '@app/services/summary.service';
import { IncomeVsExpenseChartComponent } from '@app/features/charts/components/income-vs-expense-chart/income-vs-expense-chart.component';
import { ExpenseChartComponent } from '@app/features/charts/components/expense-chart/expense-chart.component';
import { ExpenseBySourceChartComponent } from '@app/features/charts/components/expense-by-source-chart/expense-by-source-chart.component';
import { ComparisonChartComponent } from '@app/features/charts/components/comparison-chart/comparison-chart.component';
import { SearchableSelectComponent } from '@shared/searchable-select/searchable-select.component';
import { Subscription } from 'rxjs';

interface MonthOption {
  key: string;
  label: string;
  startDate: Date;
}

@Component({
  selector: 'app-home',
  standalone: true,
  imports: [
    ...MATERIAL_IMPORTS,
    CommonModule,
    TranslateModule,
    IncomeVsExpenseChartComponent,
    ExpenseChartComponent,
    ExpenseBySourceChartComponent,
    ComparisonChartComponent,
    SearchableSelectComponent
  ],
  templateUrl: './home.component.html',
  styleUrl: './home.component.css'
})
export class HomeComponent implements OnInit, OnDestroy {
  languages: Language[] = [
    { code: 'en', name: 'English', flag: '🇬🇧' },
    { code: 'es', name: 'Español', flag: '🇪🇸' }
  ];

  currentLanguage: string;
  readonly today: Date;
  readonly currentYear: number;
  monthOptions: MonthOption[] = [];
  selectedMonthKey: string | null = null;
  summary: SummaryResponse | null = null;
  investmentTotal = 0;
  loading = true;
  error = '';
  private summarySubscription?: Subscription;

  constructor(
    private translateService: AppTranslateService,
    private summaryService: SummaryService
  ) {
    this.currentLanguage = translateService.getCurrentLanguage();
    this.today = new Date();
    this.today.setHours(0, 0, 0, 0);
    this.currentYear = this.today.getFullYear();

    this.buildMonthOptions();
    this.selectedMonthKey = this.monthOptions.at(-1)?.key ?? null;
  }

  ngOnInit(): void {
    const availableLanguages = this.translateService.getAvailableLanguages();
    this.languages = this.languages.filter(lang =>
      availableLanguages.includes(lang.code)
    );

    if (this.selectedMonthKey) {
      this.onMonthSelected(this.selectedMonthKey);
    }
  }

  ngOnDestroy(): void {
    this.summarySubscription?.unsubscribe();
  }

  onMonthSelected(monthKey: unknown): void {
    if (typeof monthKey !== 'string') return;
    const month = this.monthOptions.find(option => option.key === monthKey);
    if (!month) return;

    const monthEnd = new Date(
      month.startDate.getFullYear(),
      month.startDate.getMonth() + 1,
      0
    );
    const endDate = monthEnd > this.today ? this.today : monthEnd;
    this.selectedMonthKey = month.key;
    this.loadSummary(month.startDate, endDate);
  }

  changeLanguage(langCode: string): void {
    this.translateService.setLanguage(langCode);
    this.currentLanguage = langCode;
    this.buildMonthOptions();
  }

  private buildMonthOptions(): void {
    const locale = this.currentLanguage === 'es' ? 'es-ES' : 'en-US';
    this.monthOptions = Array.from({ length: this.today.getMonth() + 1 }, (_, index) => {
      const startDate = new Date(this.currentYear, index, 1);
      return {
        key: `${startDate.getFullYear()}-${String(index + 1).padStart(2, '0')}`,
        label: new Intl.DateTimeFormat(locale, { month: 'long' }).format(startDate),
        startDate
      };
    });
  }

  private loadSummary(startDate: Date, endDate: Date): void {
    this.summarySubscription?.unsubscribe();
    this.loading = true;
    this.error = '';
    this.summary = null;
    this.investmentTotal = 0;

    this.summarySubscription = this.summaryService
      .getSummary(this.formatDate(startDate), this.formatDate(endDate))
      .subscribe({
        next: (res) => {
          this.summary = res.response;
          this.investmentTotal = this.summary.totals_over_time
            .reduce((acc, total) => acc + (total.investment ?? 0), 0);
          this.loading = false;
        },
        error: () => {
          this.error = 'home.load_error';
          this.loading = false;
        }
      });
  }

  private formatDate(date: Date): string {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  }
}
