import { CommonModule } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { ChartData, ChartOptions } from 'chart.js';
import { BaseChartDirective } from 'ng2-charts';
import { map } from 'rxjs';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import {
  AllocationBreakdown,
  HolderAnalysis,
  SummaryService,
  WealthAnalysisResponse,
} from '@app/services/summary.service';

type AllocationKey = keyof AllocationBreakdown;

interface AllocationMeta {
  key: AllocationKey;
  labelKey: string;
  color: string;
}

interface ChartSlice {
  key: string;
  label: string;
  value: number;
  percent: number;
  color: string;
}

const ALLOCATION_META: AllocationMeta[] = [
  { key: 'equity', labelKey: 'wealth_analysis.allocation.equity', color: '#4f5fdb' },
  { key: 'fixed_income', labelKey: 'wealth_analysis.allocation.fixed_income', color: '#0f9f95' },
  { key: 'mixed', labelKey: 'wealth_analysis.allocation.mixed', color: '#a78bfa' },
  { key: 'other', labelKey: 'wealth_analysis.allocation.other', color: '#f59e0b' },
  { key: 'cash', labelKey: 'wealth_analysis.allocation.cash', color: '#64748b' },
  { key: 'deposits', labelKey: 'wealth_analysis.allocation.deposits', color: '#16a34a' },
];

@Component({
  selector: 'app-wealth-analysis',
  standalone: true,
  imports: [
    CommonModule,
    RouterLink,
    TranslateModule,
    ...MATERIAL_IMPORTS,
    BaseChartDirective,
  ],
  templateUrl: './wealth-analysis.component.html',
  styleUrl: './wealth-analysis.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class WealthAnalysisComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly summaryService = inject(SummaryService);
  private readonly translate = inject(TranslateService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  readonly loading = signal(true);
  readonly error = signal(false);
  readonly analysis = signal<WealthAnalysisResponse | null>(null);
  readonly selectedUserId = signal<number | null>(null);

  private readonly language = toSignal(
    this.translate.onLangChange.pipe(map(event => event.lang)),
    { initialValue: this.translate.getCurrentLang() || 'es' },
  );

  readonly locale = computed(() =>
    this.language().startsWith('es') ? 'es-ES' : 'en-GB'
  );
  readonly holders = computed(() => this.analysis()?.holders ?? []);
  readonly activeHolder = computed<HolderAnalysis | null>(() => {
    const holders = this.holders();
    const selected = this.selectedUserId();
    return holders.find(holder => holder.user_id === selected) ?? holders[0] ?? null;
  });

  readonly hasWarnings = computed(() => {
    const holder = this.activeHolder();
    return !!holder && (holder.unreconciled_accounts > 0 || holder.unvalued_positions > 0);
  });

  readonly portfolioSlices = computed<ChartSlice[]>(() => {
    this.language();
    const holder = this.activeHolder();
    if (!holder || holder.total <= 0) {
      return [];
    }
    const items = [
      {
        key: 'cash',
        label: this.translate.instant('wealth_analysis.buckets.cash'),
        value: holder.cash,
        color: '#4f5fdb',
      },
      {
        key: 'deposits',
        label: this.translate.instant('wealth_analysis.buckets.deposits'),
        value: holder.deposits,
        color: '#14b8a6',
      },
      {
        key: 'investments',
        label: this.translate.instant('wealth_analysis.buckets.investments'),
        value: holder.investments,
        color: '#7057d9',
      },
    ];
    return items
      .filter(item => item.value > 0)
      .map(item => ({
        ...item,
        percent: holder.total > 0 ? (item.value / holder.total) * 100 : 0,
      }));
  });

  readonly allocationSlices = computed<ChartSlice[]>(() => {
    this.language();
    const holder = this.activeHolder();
    if (!holder || holder.total <= 0) {
      return [];
    }
    const total = holder.total;
    return ALLOCATION_META
      .map(meta => {
        const value = Number(holder.allocation[meta.key] ?? 0);
        return {
          key: meta.key,
          label: this.translate.instant(meta.labelKey),
          value,
          percent: total > 0 ? (value / total) * 100 : 0,
          color: meta.color,
        };
      })
      .filter(slice => slice.value > 0);
  });

  readonly portfolioChartData = computed<ChartData<'doughnut'>>(() => {
    const slices = this.portfolioSlices();
    return {
      labels: slices.map(slice => slice.label),
      datasets: [{
        data: slices.map(slice => slice.value),
        backgroundColor: slices.map(slice => slice.color),
        borderColor: '#ffffff',
        borderWidth: 2,
        hoverOffset: 4,
      }],
    };
  });

  readonly allocationChartData = computed<ChartData<'doughnut'>>(() => {
    const slices = this.allocationSlices();
    return {
      labels: slices.map(slice => slice.label),
      datasets: [{
        data: slices.map(slice => slice.value),
        backgroundColor: slices.map(slice => slice.color),
        borderColor: '#ffffff',
        borderWidth: 2,
        hoverOffset: 4,
      }],
    };
  });

  readonly portfolioChartOptions = computed(() => this.createDoughnutOptions());
  readonly allocationChartOptions = computed(() => this.createDoughnutOptions());

  readonly accountCashRows = computed(() =>
    [...(this.activeHolder()?.accounts ?? [])]
      .filter(account => account.cash > 0)
      .sort((a, b) => b.cash - a.cash)
  );

  readonly accountCashChartData = computed<ChartData<'bar'>>(() => {
    this.language();
    const rows = this.accountCashRows();
    return {
      labels: rows.map(row =>
        row.is_shared
          ? `${this.truncateLabel(row.account_name, 28)} · ${this.formatPercent(row.share_pct)}`
          : this.truncateLabel(row.account_name, 34)
      ),
      datasets: [{
        label: this.translate.instant('wealth_analysis.charts.your_share'),
        data: rows.map(row => row.cash),
        backgroundColor: rows.map(row => row.is_shared ? '#7057d9' : '#4f5fdb'),
        borderRadius: 5,
      }],
    };
  });

  readonly accountCashChartOptions = computed(() => this.createBarOptions(false));
  readonly accountCashChartHeight = computed(() =>
    Math.max(220, this.accountCashRows().length * 40 + 70)
  );

  readonly depositRows = computed(() => this.activeHolder()?.deposits_list ?? []);

  readonly depositsChartData = computed<ChartData<'bar'>>(() => {
    this.language();
    const rows = this.depositRows();
    return {
      labels: rows.map(row =>
        this.truncateLabel(`${row.description} · ${row.account_name}`, 38)
      ),
      datasets: [{
        label: this.translate.instant('wealth_analysis.charts.your_share'),
        data: rows.map(row => row.amount),
        backgroundColor: '#14b8a6',
        borderRadius: 5,
      }],
    };
  });

  readonly depositsChartOptions = computed(() => this.createBarOptions(false));
  readonly depositsChartHeight = computed(() =>
    Math.max(210, this.depositRows().length * 44 + 70)
  );

  readonly holdingRows = computed(() => this.activeHolder()?.holdings ?? []);

  readonly holdingsChartData = computed<ChartData<'bar'>>(() => {
    this.language();
    const rows = this.holdingRows();
    return {
      labels: rows.map(row => this.truncateLabel(row.name, 36)),
      datasets: [
        {
          label: this.translate.instant('wealth_analysis.charts.invested'),
          data: rows.map(row => row.invested),
          backgroundColor: '#c7d2fe',
          borderRadius: 5,
        },
        {
          label: this.translate.instant('wealth_analysis.charts.current_value'),
          data: rows.map(row => row.value),
          backgroundColor: '#4f5fdb',
          borderRadius: 5,
        },
      ],
    };
  });

  readonly holdingsChartOptions = computed(() => this.createBarOptions(true));
  readonly holdingsChartHeight = computed(() =>
    Math.max(240, this.holdingRows().length * 44 + 84)
  );

  ngOnInit(): void {
    this.route.paramMap
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(params => {
        const raw = params.get('holderId');
        const parsed = raw !== null && /^\d+$/.test(raw) ? Number(raw) : null;
        this.selectedUserId.set(parsed);
        this.ensureSelection();
      });
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.error.set(false);
    this.summaryService.getWealthAnalysis()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: response => {
          this.analysis.set(response.response);
          this.loading.set(false);
          this.ensureSelection();
        },
        error: () => {
          this.analysis.set(null);
          this.error.set(true);
          this.loading.set(false);
        },
      });
  }

  private ensureSelection(): void {
    const holders = this.holders();
    if (!holders.length) {
      return;
    }
    const selected = this.selectedUserId();
    if (selected !== null && holders.some(holder => holder.user_id === selected)) {
      return;
    }
    const first = holders[0];
    void this.router.navigate(['/analysis', first.user_id], { replaceUrl: true });
  }

  initials(holder: HolderAnalysis): string {
    const parts = holder.name.split(/\s+/).filter(Boolean);
    const first = parts[0]?.[0] ?? '';
    const second = parts[1]?.[0] ?? '';
    return `${first}${second}`.toUpperCase() || '?';
  }

  sharePercent(value: number, total: number): number {
    return total > 0 ? (value / total) * 100 : 0;
  }

  formatCurrency(value: number | null | undefined): string {
    if (value == null || Number.isNaN(value)) {
      return '—';
    }
    return new Intl.NumberFormat(this.locale(), {
      style: 'currency',
      currency: 'EUR',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  }

  formatCompactCurrency(value: number): string {
    return new Intl.NumberFormat(this.locale(), {
      style: 'currency',
      currency: 'EUR',
      notation: 'compact',
      maximumFractionDigits: 1,
    }).format(value);
  }

  formatPercent(value: number | null | undefined): string {
    if (value == null || Number.isNaN(value)) {
      return '—';
    }
    return `${new Intl.NumberFormat(this.locale(), {
      minimumFractionDigits: 0,
      maximumFractionDigits: 1,
    }).format(value)}%`;
  }

  formatDate(value: string | null | undefined): string {
    if (!value) {
      return '—';
    }
    const date = new Date(`${value}T00:00:00`);
    if (Number.isNaN(date.getTime())) {
      return value;
    }
    return new Intl.DateTimeFormat(this.locale(), {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    }).format(date);
  }

  isPositive(value: number): boolean {
    return value > 0;
  }

  private truncateLabel(value: string, maxLength: number): string {
    if (value.length <= maxLength) {
      return value;
    }
    return `${value.slice(0, maxLength - 1).trimEnd()}…`;
  }

  private createDoughnutOptions(): ChartOptions<'doughnut'> {
    this.language();
    return {
      responsive: true,
      maintainAspectRatio: false,
      cutout: '64%',
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: context => {
              const value = Number(context.parsed);
              const data = (context.dataset.data ?? []).map(item => Number(item));
              const total = data.reduce((sum, item) => sum + item, 0);
              const percent = total > 0 ? (value / total) * 100 : 0;
              return `${context.label ?? ''}: ${this.formatCurrency(value)} (${this.formatPercent(percent)})`;
            },
          },
        },
      },
    };
  }

  private createBarOptions(showLegend: boolean): ChartOptions<'bar'> {
    this.language();
    return {
      indexAxis: 'y',
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: showLegend,
          position: 'bottom',
          labels: {
            usePointStyle: true,
            pointStyle: 'circle',
            padding: 14,
            font: { size: 12 },
          },
        },
        tooltip: {
          callbacks: {
            label: context => {
              const raw = context.parsed as unknown as { x?: number; y?: number } | number;
              const value = typeof raw === 'number' ? raw : Number(raw.x ?? raw.y ?? 0);
              return `${context.dataset.label ?? ''}: ${this.formatCurrency(value)}`;
            },
          },
        },
      },
      scales: {
        x: {
          beginAtZero: true,
          grid: { color: '#eef0f5' },
          ticks: {
            callback: value => this.formatCompactCurrency(Number(value)),
          },
        },
        y: {
          grid: { display: false },
          ticks: { autoSkip: false },
        },
      },
    };
  }
}
