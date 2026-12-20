import { CurrencyPipe, DatePipe, DecimalPipe, registerLocaleData } from '@angular/common';
import localeEs from '@angular/common/locales/es';
import { Component, DestroyRef, effect, inject, OnInit, signal, computed } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { ChartData, ChartOptions } from 'chart.js';
import { BaseChartDirective } from 'ng2-charts';
import { finalize, switchMap } from 'rxjs';
import { Position, PositionList, PositionStatus } from '@investments_models/Position';
import { MarketQuoteService } from '@investments_services/market-quote.service';
import { PositionService } from '@investments_services/position.service';
import { InvestmentInstrumentService } from '@investments_services/investment-instrument.service';
import { PurchaseHistoryDialogComponent } from './purchase-history-dialog.component';
import { SearchableSelectComponent } from '@shared/searchable-select/searchable-select.component';
import { DataTableComponent } from '@app/shared/components/data-table/data-table.component';
import { DataTableCellDirective } from '@app/shared/components/data-table/data-table-cell.directive';
import { DataTableColumn } from '@app/shared/components/data-table/data-table.types';

registerLocaleData(localeEs);

@Component({
  selector: 'app-investments-dashboard',
  standalone: true,
  imports: [
    CurrencyPipe, DatePipe, DecimalPipe, TranslateModule, MatButtonModule, MatCardModule, MatFormFieldModule,
    MatIconModule, MatInputModule, MatSelectModule, BaseChartDirective, SearchableSelectComponent,
    DataTableComponent, DataTableCellDirective,
  ],
  templateUrl: './investments-dashboard.component.html',
  styleUrl: './investments-dashboard.component.css',
})
export class InvestmentsDashboardComponent implements OnInit {
  private readonly positions = inject(PositionService);
  private readonly market = inject(MarketQuoteService);
  private readonly dialog = inject(MatDialog);
  private readonly destroyRef = inject(DestroyRef);
  private readonly instrumentLegService = inject(InvestmentInstrumentService);
  readonly translate = inject(TranslateService);

  readonly columns: DataTableColumn<Position>[] = [
    {
      field: 'name',
      header: 'investments_dashboard.position',
      type: 'text',
      minWidth: '18rem',
      autoHeight: true,
      wrapText: true,
    },
    { field: 'category_name', header: 'investments_dashboard.col.category', type: 'text' },
    {
      field: 'units',
      header: 'investments_dashboard.col.units',
      type: 'text',
      formatter: value => value == null
        ? '—'
        : new Intl.NumberFormat('es-ES', { maximumFractionDigits: 8 }).format(Number(value)),
    },
    { field: 'avg_price', header: 'investments_dashboard.avg_price', type: 'amount', currencyField: 'currency', footer: 'none' },
    {
      field: 'last_price',
      header: 'investments_dashboard.latest_price',
      type: 'amount',
      currencyField: 'quote_currency',
      footer: 'none',
      autoHeight: true,
      wrapText: true,
    },
    { field: 'net_contributed', header: 'investments_dashboard.col.contributed', type: 'amount', currencyField: 'currency', footer: 'none' },
    {
      field: 'value',
      header: 'investments_dashboard.kpi.market_value',
      type: 'amount',
      currencyField: 'currency',
      footer: 'none',
      autoHeight: true,
      wrapText: true,
    },
    {
      field: 'unrealized_pl',
      header: 'investments_dashboard.kpi.unrealized_pl',
      type: 'amount',
      currencyField: 'currency',
      footer: 'none',
      autoHeight: true,
      wrapText: true,
    },
    {
      field: 'position_status',
      header: 'investments_dashboard.col.status',
      type: 'text',
      formatter: (_value, row) => `investments_dashboard.status.${row.position_status}`,
    },
  ];
  readonly listing = signal<PositionList | null>(null);
  readonly busy = signal(false);
  readonly error = signal('');
  readonly query = signal('');
  readonly category = signal('');
  readonly status = signal<PositionStatus | ''>('');
  readonly statusOptions = [
    { value: '', label: 'investments_dashboard.filter.all' },
    { value: 'ACTIVE', label: 'investments_dashboard.status.ACTIVE' },
    { value: 'CLOSED', label: 'investments_dashboard.status.CLOSED' },
  ];
  readonly showClosed = signal(false);
  readonly expanded = signal<number | null>(null);
  readonly expandedPosition = computed(() =>
    this.filtered().find(row => row.investment_id === this.expanded()) ?? null,
  );
  readonly componentSort = signal<'name' | 'weight'>('weight');
  readonly series = signal<ChartData<'line'> | null>(null);
  readonly seriesLoading = signal(false);
  readonly seriesError = signal(false);
  readonly seriesOptions: ChartOptions<'line'> = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false } },
  };

  readonly categories = computed(() => {
    const names = this.listing()?.positions.flatMap(row => row.category_name ? [row.category_name] : []);
    return [...new Set(names)].sort((a, b) => a.localeCompare(b));
  });

  readonly categoryOptions = computed(() => [
    { value: '', label: this.translate.instant('investments_dashboard.filter.all') },
    ...this.categories().map(name => ({ value: name, label: name })),
  ]);

  setCategoryFilter(value: unknown): void {
    this.category.set(typeof value === 'string' ? value : '');
  }

  setStatusFilter(value: unknown): void {
    this.status.set(value === 'ACTIVE' || value === 'CLOSED' ? value : '');
  }

  readonly membersByParent = computed(() => {
    const members = new Map<number, Position[]>();
    for (const row of this.listing()?.positions ?? []) {
      if (row.parent_investment_id == null) continue;
      const current = members.get(row.parent_investment_id) ?? [];
      current.push(row);
      members.set(row.parent_investment_id, current);
    }
    for (const funds of members.values()) {
      funds.sort((a, b) => b.cash_in - a.cash_in || a.name.localeCompare(b.name));
    }
    return members;
  });

  readonly filtered = computed(() => {
    const query = this.query().trim().toLowerCase();
    const category = this.category();
    const status = this.status();
    return this.listing()?.positions.filter(row =>
      row.parent_investment_id == null &&
      (!category || row.category_name === category) &&
      (status ? row.position_status === status : this.showClosed() || row.position_status !== 'CLOSED') &&
      (!query || [
        row.name, row.instrument_name, row.isin, row.ticker, row.exchange, row.quote_symbol,
        row.category_name, row.account_name, row.asset_class,
        ...row.composition.flatMap(item => [item.name, item.isin]),
        ...(this.membersByParent().get(row.investment_id)?.flatMap(item => [item.name, item.isin]) ?? []),
      ].some(value => value?.toLowerCase().includes(query)))
    ) ?? [];
  });

  constructor() {
    effect(() => {
      if (!this.expandedPosition()) {
        this.expanded.set(null);
      }
    });
  }

  ngOnInit(): void {
    this.load();
  }

  load(refresh = false, investmentId?: number): void {
    if (this.busy()) return;
    this.busy.set(true);
    this.error.set('');

    const request = investmentId === undefined
      ? this.positions.list(refresh)
      : this.positions.get(investmentId, true).pipe(switchMap(() => this.positions.list()));
    request.pipe(
      takeUntilDestroyed(this.destroyRef),
      finalize(() => this.busy.set(false)),
    ).subscribe({
      next: ({ response }) => {
        if (!this.listing()) {
          this.expanded.set(response.positions.find(row => row.has_members)?.investment_id ?? null);
        }
        this.listing.set(response);
      },
      error: () => this.error.set(refresh ? 'investments_dashboard.refresh_error' : 'investments_dashboard.load_error'),
    });
  }

  toggleClosed(): void {
    this.showClosed.set(!this.showClosed());
    this.status.set('');
  }

  toggleComposition(row: Position): void {
    this.expanded.set(this.expanded() === row.investment_id ? null : row.investment_id);
    this.series.set(null);
    this.seriesError.set(false);
  }

  sortedComposition(row: Position) {
    return row.composition.toSorted((a, b) => this.componentSort() === 'name'
      ? a.name.localeCompare(b.name) : b.weight - a.weight);
  }

  editComposition(_row: Position): void {
    // Instruments are now managed from the investments table (expand row)
  }

  openPurchases(row: Position): void {
    this.dialog.open(PurchaseHistoryDialogComponent, {
      data: { investmentId: row.investment_id, name: row.name },
      width: '50rem',
      maxWidth: 'calc(100vw - 2rem)',
      autoFocus: 'first-heading',
      ariaModal: true,
    });
  }

  loadComponentHistory(instrumentId: number, name: string, investmentId: number): void {
    this.series.set(null);
    this.seriesLoading.set(true);
    this.seriesError.set(false);
    const end = new Date();
    const start = new Date(end);
    start.setFullYear(start.getFullYear() - 1);
    this.market.getInstrumentHistory(instrumentId, start.toISOString().slice(0, 10), end.toISOString().slice(0, 10), true)
      .pipe(takeUntilDestroyed(this.destroyRef), finalize(() => this.seriesLoading.set(false)))
      .subscribe({
        next: ({ response }) => {
          if (this.expanded() !== investmentId) return;
          if (!response.length) {
            this.seriesError.set(true);
            return;
          }
          this.series.set({
            labels: response.map(point => point.quoted_at.slice(0, 10)),
            datasets: [{ label: name, data: response.map(point => point.price), borderColor: '#4f46e5' }],
          });
        },
        error: () => this.seriesError.set(true),
      });
  }
}
