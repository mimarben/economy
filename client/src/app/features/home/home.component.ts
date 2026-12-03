import { Component, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormBuilder, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { AppTranslateService } from '@app/utils/app-translate.service';
import { LanguageBase as Language } from '@core_models/LanguageBase';
import { TranslateModule } from '@ngx-translate/core';
import { SummaryService, SummaryResponse } from '@app/services/summary.service';
import { IncomeVsExpenseChartComponent } from '@app/features/charts/components/income-vs-expense-chart/income-vs-expense-chart.component';
import { ExpenseChartComponent } from '@app/features/charts/components/expense-chart/expense-chart.component';
import { ExpenseBySourceChartComponent } from '@app/features/charts/components/expense-by-source-chart/expense-by-source-chart.component';
import { ComparisonChartComponent } from '@app/features/charts/components/comparison-chart/comparison-chart.component';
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
    ReactiveFormsModule,
    TranslateModule,
    IncomeVsExpenseChartComponent,
    ExpenseChartComponent,
    ExpenseBySourceChartComponent,
    ComparisonChartComponent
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
  readonly filterForm: FormGroup;
  monthOptions: MonthOption[] = [];
  selectedMonthKey: string | null = null;
  summary: SummaryResponse | null = null;
  investmentTotal = 0;
  loading = true;
  error = '';
  private summarySubscription?: Subscription;

  constructor(
    private formBuilder: FormBuilder,
    private translateService: AppTranslateService,
    private summaryService: SummaryService
  ) {
    this.currentLanguage = translateService.getCurrentLanguage();
    this.today = new Date();
    this.today.setHours(0, 0, 0, 0);

    const monthStart = new Date(this.today.getFullYear(), this.today.getMonth(), 1);
    this.filterForm = this.formBuilder.group({
      startDate: [monthStart, Validators.required],
      endDate: [this.today, Validators.required]
    });

    this.buildMonthOptions();
    this.selectedMonthKey = this.monthOptions.at(-1)?.key ?? null;
  }

  ngOnInit(): void {
    const availableLanguages = this.translateService.getAvailableLanguages();
    this.languages = this.languages.filter(lang =>
      availableLanguages.includes(lang.code)
    );

    const startDate = this.filterForm.get('startDate')?.value as Date;
    this.loadSummary(startDate, this.today);
  }

  ngOnDestroy(): void {
    this.summarySubscription?.unsubscribe();
  }

  onMonthSelected(monthKey: string): void {
    const month = this.monthOptions.find(option => option.key === monthKey);
    if (!month) return;

    const monthEnd = new Date(
      month.startDate.getFullYear(),
      month.startDate.getMonth() + 1,
      0
    );
    const endDate = monthEnd > this.today ? this.today : monthEnd;
    this.selectedMonthKey = month.key;
    this.filterForm.setValue({ startDate: month.startDate, endDate });
    this.loadSummary(month.startDate, endDate);
  }

  onCustomDateChanged(): void {
    this.selectedMonthKey = null;
    this.error = '';
  }

  applyCustomRange(): void {
    const { startDate, endDate } = this.filterForm.value;
    if (!(startDate instanceof Date) || !(endDate instanceof Date)) {
      this.error = 'home.dates_required';
      return;
    }

    if (startDate > endDate) {
      this.error = 'home.invalid_date_range';
      return;
    }

    this.selectedMonthKey = null;
    this.loadSummary(startDate, endDate);
  }

  changeLanguage(langCode: string): void {
    this.translateService.setLanguage(langCode);
    this.currentLanguage = langCode;
    this.buildMonthOptions();
  }

  isDateRangeInvalid(): boolean {
    const { startDate, endDate } = this.filterForm.value;
    return startDate instanceof Date && endDate instanceof Date && startDate > endDate;
  }

  private buildMonthOptions(): void {
    const locale = this.currentLanguage === 'es' ? 'es-ES' : 'en-US';
    this.monthOptions = Array.from({ length: this.today.getMonth() + 1 }, (_, index) => {
      const startDate = new Date(this.today.getFullYear(), index, 1);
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
