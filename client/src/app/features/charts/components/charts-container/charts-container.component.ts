import { Component, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormBuilder, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { SummaryService, SummaryResponse, PeriodType } from '@app/services/summary.service';
import { ApiResponse } from '@app/models/core/APIResponse';
import { EMPTY, Observable, Subject, catchError, combineLatest, finalize, startWith, switchMap, takeUntil, tap } from 'rxjs';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { ExpenseChartComponent } from '../expense-chart/expense-chart.component';
import { IncomeChartComponent } from '../income-chart/income-chart.component';
import { InvestmentChartComponent } from '../investment-chart/investment-chart.component';
import { ComparisonChartComponent } from '../comparison-chart/comparison-chart.component';
import { IncomeVsExpenseChartComponent } from '../income-vs-expense-chart/income-vs-expense-chart.component';
import { ExpenseBySourceChartComponent } from '../expense-by-source-chart/expense-by-source-chart.component';
import { ExpenseByUserChartComponent } from '../expense-by-user-chart/expense-by-user-chart.component';
import { TranslateModule } from '@ngx-translate/core';
import { SearchableSelectComponent } from '@shared/searchable-select/searchable-select.component';

@Component({
  selector: 'app-charts-container',
  templateUrl: './charts-container.component.html',
  styleUrls: ['./charts-container.component.scss'],
  imports: [
    CommonModule,
    ReactiveFormsModule,
    TranslateModule,
    ...MATERIAL_IMPORTS,
    ExpenseChartComponent,
    IncomeChartComponent,
    InvestmentChartComponent,
    ComparisonChartComponent,
    IncomeVsExpenseChartComponent,
    ExpenseBySourceChartComponent,
    ExpenseByUserChartComponent,
    SearchableSelectComponent,
  ],
  standalone: true
})
export class ChartsContainerComponent implements OnInit, OnDestroy {
  filterForm: FormGroup;
  summary: SummaryResponse | null = null;
  loading = false;
  error: string | null = null;
  periodType: PeriodType = 'month';
  private destroy$ = new Subject<void>();
  private summaryRequests$ = new Subject<Observable<ApiResponse<SummaryResponse>>>();

  constructor(
    private fb: FormBuilder,
    private summaryService: SummaryService
  ) {
    this.filterForm = this.fb.group({
      period: ['month'],
      startDate: [null],
      endDate: [null],
    });
  }

  ngOnInit(): void {
    this.summaryRequests$
      .pipe(
        switchMap(request => {
          this.loading = true;
          this.error = null;
          return request.pipe(
            tap(response => this.summary = response.response),
            catchError(() => {
              this.summary = null;
              this.error = 'charts.load_error';
              return EMPTY;
            }),
            finalize(() => this.loading = false),
          );
        }),
        takeUntil(this.destroy$),
      )
      .subscribe();

    this.filterForm.get('period')?.valueChanges
      .pipe(takeUntil(this.destroy$))
      .subscribe((period) => {
        this.periodType = period as PeriodType;
        this.onPeriodChange();
      });

    const startDateControl = this.filterForm.get('startDate');
    const endDateControl = this.filterForm.get('endDate');
    if (startDateControl && endDateControl) {
      combineLatest([
        startDateControl.valueChanges.pipe(startWith(startDateControl.value)),
        endDateControl.valueChanges.pipe(startWith(endDateControl.value)),
      ])
        .pipe(takeUntil(this.destroy$))
        .subscribe(([startDate, endDate]) => {
          if (!startDate || !endDate) {
            if (this.periodType === 'custom') {
              this.summaryRequests$.next(EMPTY);
              this.summary = null;
              this.error = null;
            }
            return;
          }

          this.periodType = 'custom';
          this.filterForm.get('period')?.setValue('custom', { emitEvent: false });
          this.loadCustomRange();
        });
    }

    this.loadMonthlySummary();
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  onPeriodChange(): void {
    switch (this.periodType) {
      case 'today':
        this.clearDateRange();
        this.loadTodaySummary();
        break;
      case 'week':
        this.clearDateRange();
        this.loadWeeklySummary();
        break;
      case 'month':
        this.clearDateRange();
        this.loadMonthlySummary();
        break;
      case 'year':
        this.clearDateRange();
        this.loadYearlySummary();
        break;
      case 'custom':
        if (this.hasCompleteDateRange()) {
          this.loadCustomRange();
        } else {
          this.summaryRequests$.next(EMPTY);
          this.summary = null;
          this.error = null;
        }
        break;
    }
  }

  loadCustomRange(): void {
    const startDate = this.filterForm.get('startDate')?.value;
    const endDate = this.filterForm.get('endDate')?.value;

    const start = this.toValidDate(startDate);
    const end = this.toValidDate(endDate);
    if (!start || !end) {
      this.error = 'charts.dates_required';
      this.summary = null;
      return;
    }

    if (start > end) {
      this.summaryRequests$.next(EMPTY);
      this.error = 'charts.invalid_date_range';
      this.summary = null;
      return;
    }

    this.requestSummary(this.summaryService.getSummary(this.formatDate(start), this.formatDate(end)));
  }

  private loadTodaySummary(): void {
    this.requestSummary(this.summaryService.getTodaySummary());
  }

  private loadWeeklySummary(): void {
    this.requestSummary(this.summaryService.getWeekSummary());
  }

  private loadMonthlySummary(): void {
    this.requestSummary(this.summaryService.getMonthSummary());
  }

  private loadYearlySummary(): void {
    this.requestSummary(this.summaryService.getYearSummary());
  }

  private requestSummary(request: Observable<ApiResponse<SummaryResponse>>): void {
    this.summaryRequests$.next(request);
  }

  private hasCompleteDateRange(): boolean {
    return !!this.toValidDate(this.filterForm.get('startDate')?.value)
      && !!this.toValidDate(this.filterForm.get('endDate')?.value);
  }

  private clearDateRange(): void {
    this.filterForm.get('startDate')?.setValue(null, { emitEvent: false });
    this.filterForm.get('endDate')?.setValue(null, { emitEvent: false });
  }

  private toValidDate(value: unknown): Date | null {
    if (!(value instanceof Date) || Number.isNaN(value.getTime())) {
      return null;
    }
    return value;
  }

  private formatDate(date: Date): string {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  }
}
