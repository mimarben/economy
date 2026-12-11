import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { BaseChartDirective } from 'ng2-charts';
import { ChartConfiguration } from 'chart.js';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { map } from 'rxjs';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import {
  SummaryService,
  WealthAccount,
  WealthSummaryResponse,
} from '@app/services/summary.service';

interface HolderCash {
  key: string;
  name: string;
  cash: number;
}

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
  private readonly language = toSignal(
    this.translate.onLangChange.pipe(map(event => event.lang)),
    { initialValue: this.translate.getCurrentLang() || 'es' },
  );

  readonly loading = signal(true);
  readonly error = signal(false);
  readonly summary = signal<WealthSummaryResponse | null>(null);
  readonly displayedColumns = ['account', 'cash'];
  readonly cashAccounts = computed(() =>
    this.summary()?.accounts.filter(account => account.cash !== null) ?? []
  );
  readonly holderBalances = computed<HolderCash[]>(() => {
    this.language();
    const balances = new Map<string, { name: string; cents: number }>();

    for (const account of this.cashAccounts()) {
      if (account.cash === null) continue;

      const ownerNames = account.owner_names
        ? account.owner_names.filter(Boolean)
        : account.owners.split(/\s+\+\s+/).filter(Boolean);
      const owners = ownerNames.length
        ? ownerNames.map((name, index) => ({
          key: String(account.owner_ids?.[index] ?? name),
          name,
        }))
        : [{ key: 'unassigned', name: this.translate.instant('wealth.unassigned') }];

      const totalCents = Math.round(account.cash * 100);
      const equalShare = Math.trunc(totalCents / owners.length);
      let remainingCents = totalCents - equalShare * owners.length;

      for (const owner of owners) {
        const roundingCent = Math.sign(remainingCents);
        const ownerCents = equalShare + roundingCent;
        remainingCents -= roundingCent;
        const current = balances.get(owner.key);
        balances.set(owner.key, {
          name: owner.name,
          cents: (current?.cents ?? 0) + ownerCents,
        });
      }
    }

    return [...balances.entries()]
      .map(([key, balance]) => ({
        key,
        name: balance.name,
        cash: balance.cents / 100,
      }))
      .sort((a, b) => b.cash - a.cash || a.name.localeCompare(b.name));
  });
  readonly cashTotal = computed(() =>
    this.holderBalances().reduce((total, holder) => total + holder.cash, 0)
  );
  readonly holderChartType = 'bar' as const;
  readonly holderChartData = computed<ChartConfiguration<'bar'>['data']>(() => {
    this.language();
    const holders = this.holderBalances();
    return {
      labels: holders.map(holder => holder.name),
      datasets: [{
        label: this.translate.instant('wealth.cash'),
        data: holders.map(holder => holder.cash),
        backgroundColor: '#4f5fdb',
        borderRadius: 5,
      }],
    };
  });
  readonly holderChartOptions: ChartConfiguration<'bar'>['options'] = {
    indexAxis: 'y',
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
      tooltip: {
        callbacks: {
          label: context => this.formatCurrency(Number(context.parsed.x)),
        },
      },
    },
    scales: {
      x: {
        beginAtZero: true,
        ticks: {
          callback: value => this.formatCurrency(Number(value)),
        },
      },
      y: { grid: { display: false } },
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
}
