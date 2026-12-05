import { CommonModule } from '@angular/common';
import { Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { ChartData, ChartOptions } from 'chart.js';
import { BaseChartDirective } from 'ng2-charts';
import { finalize, map } from 'rxjs';
import { Position, PositionList } from '@investments_models/Position';
import { PositionService } from '@investments_services/position.service';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';

interface CurrencyPositionChart {
  currency: string;
  data: ChartData<'bar'>;
}

/** A parent position with its children mapped for display. */
interface GroupedPosition extends Position {
  children: Position[];
}

@Component({
  selector: 'app-summary-component',
  standalone: true,
  imports: [CommonModule, RouterLink, TranslateModule, ...MATERIAL_IMPORTS, BaseChartDirective],
  templateUrl: './summary-component.html',
  styleUrl: './summary-component.css',
})
export class SummaryComponent implements OnInit {
  private readonly destroyRef = inject(DestroyRef);
  private readonly translate = inject(TranslateService);
  private readonly positionService = inject(PositionService);

  readonly positionList = signal<PositionList | null>(null);
  readonly loading = signal(true);
  readonly error = signal(false);

  /** Track which parent investment IDs are expanded. */
  readonly expandedParents = signal<Set<number>>(new Set());

  private readonly language = toSignal(
    this.translate.onLangChange.pipe(map(event => event.lang)),
    { initialValue: this.translate.getCurrentLang() || 'es' }
  );

  private readonly chartLabels = computed(() => {
    this.language();
    return {
      invested: this.translate.instant('summary.chart_invested'),
      currentValue: this.translate.instant('summary.chart_current_value'),
    };
  });

  readonly positionTotals = computed(() => this.positionList()?.totals ?? []);

  /** Root positions (parents) with their children grouped. */
  readonly groupedPositions = computed<GroupedPosition[]>(() => {
    const all = this.positionList()?.positions ?? [];
    const childrenMap = new Map<number, Position[]>();
    const parents: GroupedPosition[] = [];

    for (const pos of all) {
      if (pos.parent_investment_id != null) {
        const list = childrenMap.get(pos.parent_investment_id) ?? [];
        list.push(pos);
        childrenMap.set(pos.parent_investment_id, list);
      } else {
        parents.push({ ...pos, children: [] });
      }
    }

    for (const parent of parents) {
      parent.children = childrenMap.get(parent.investment_id) ?? [];
    }

    return parents;
  });
  
  /** Flattened list for chart (parents only, same as before). */
  readonly positions = computed(() => this.groupedPositions());

  /** Toggle expanded state for a parent position. */
  toggleParent(investmentId: number): void {
    this.expandedParents.update(set => {
      const next = new Set(set);
      if (next.has(investmentId)) {
        next.delete(investmentId);
      } else {
        next.add(investmentId);
      }
      return next;
    });
  }

  isExpanded(investmentId: number): boolean {
    return this.expandedParents().has(investmentId);
  }

  readonly positionsByCurrency = computed<CurrencyPositionChart[]>(() => {
    const labels = this.chartLabels();
    const positions = this.positions();
    const currencies = [...new Set(positions.map(position => position.currency ?? 'EUR'))];

    return currencies.map(currency => {
      const valued = positions.filter(position =>
        (position.currency ?? 'EUR') === currency && position.value != null
      );
      return {
        currency,
        data: {
          labels: valued.map(position => position.name),
          datasets: [
            {
              label: labels.invested,
              data: valued.map(position => position.net_contributed),
              backgroundColor: '#4f5fdb',
              borderRadius: 5,
            },
            {
              label: labels.currentValue,
              data: valued.map(position => position.value ?? 0),
              backgroundColor: '#14b8a6',
              borderRadius: 5,
            },
          ],
        },
      };
    });
  });

  readonly chartOptions: ChartOptions<'bar'> = {
    indexAxis: 'y',
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { position: 'bottom' },
      tooltip: {
        callbacks: {
          label: context => `${context.dataset.label}: ${Number(context.parsed.x).toFixed(2)}`,
        },
      },
    },
    scales: {
      x: { beginAtZero: true },
      y: { grid: { display: false } },
    },
  };

  ngOnInit(): void {
    this.loadPositions();
  }

  loadPositions(): void {
    this.loading.set(true);
    this.error.set(false);

    this.positionService.list().pipe(
      takeUntilDestroyed(this.destroyRef),
      finalize(() => this.loading.set(false)),
    ).subscribe({
      next: response => this.positionList.set(response.response),
      error: () => this.error.set(true),
    });
  }
}
