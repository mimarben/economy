import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  inject,
  signal,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { BaseChartDirective } from 'ng2-charts';
import { ChartConfiguration } from 'chart.js';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import {
  SummaryService,
  WealthAccount,
  WealthSummaryResponse,
} from '@app/services/summary.service';

@Component({
  selector: 'app-wealth-summary',
  standalone: true,
  imports: [
    CommonModule,
    TranslateModule,
    ...MATERIAL_IMPORTS,
    BaseChartDirective,
  ],
  templateUrl: './wealth-summary.component.html',
  styleUrl: './wealth-summary.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class WealthSummaryComponent implements OnInit {
  private readonly summaryService = inject(SummaryService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly translate = inject(TranslateService);

  readonly loading = signal(true);
  readonly error = signal(false);
  readonly summary = signal<WealthSummaryResponse | null>(null);
  readonly displayedColumns = [
    'account',
    'wealth_type',
    'owners',
    'cash',
    'deposits',
    'investments',
    'capital',
    'status',
  ];

  chartConfig: ChartConfiguration<'bar'> = {
    type: 'bar',
    data: {
      labels: [],
      datasets: [],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: {
        mode: 'index',
        intersect: false,
      },
      scales: {
        x: {
          stacked: true,
          grid: { display: false },
        },
        y: {
          stacked: true,
          beginAtZero: true,
          ticks: {
            callback: (value) =>
              new Intl.NumberFormat('es-ES', {
                notation: 'compact',
                style: 'currency',
                currency: 'EUR',
              }).format(Number(value)),
          },
        },
      },
      plugins: {
        legend: {
          position: 'bottom',
          labels: {
            padding: 16,
            usePointStyle: true,
          },
        },
        tooltip: {
          callbacks: {
            label: (context) =>
              `${context.label}: ${Number(context.parsed).toLocaleString('es-ES', {
                style: 'currency',
                currency: 'EUR',
              })}`,
          },
        },
      },
    },
  };

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.error.set(false);
    this.summaryService.getWealthSummary()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (response) => {
          this.summary.set(response.response);
          this.updateChart(response.response);
          this.loading.set(false);
        },
        error: () => {
          this.summary.set(null);
          this.error.set(true);
          this.loading.set(false);
        },
      });
  }

  formatCurrency(value: number | null | undefined): string {
    if (value == null) {
      return '—';
    }
    return new Intl.NumberFormat('es-ES', {
      style: 'currency',
      currency: 'EUR',
      maximumFractionDigits: 2,
    }).format(value);
  }

  hasWarning(account: WealthAccount): boolean {
    return !account.cash_reconciled || account.unvalued_positions > 0;
  }

  private updateChart(summary: WealthSummaryResponse): void {
    this.chartConfig = {
      ...this.chartConfig,
      data: {
        ...this.chartConfig.data,
        labels: summary.owners.map(owner => owner.owner_name),
        datasets: [
          {
            label: this.translate.instant('wealth.cash'),
            data: summary.owners.map(owner => owner.cash),
            backgroundColor: '#4f5fdb',
            borderRadius: 5,
          },
          {
            label: this.translate.instant('wealth.deposits'),
            data: summary.owners.map(owner => owner.deposits),
            backgroundColor: '#0f9f95',
            borderRadius: 5,
          },
          {
            label: this.translate.instant('wealth.investments'),
            data: summary.owners.map(owner => owner.investments),
            backgroundColor: '#7057d9',
            borderRadius: 5,
          },
        ],
      },
    };
  }
}
