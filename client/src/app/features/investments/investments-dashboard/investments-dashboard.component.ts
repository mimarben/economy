import { CurrencyPipe, DatePipe, DecimalPipe, registerLocaleData } from '@angular/common';
import localeEs from '@angular/common/locales/es';
import { Component, DestroyRef, effect, inject, OnInit, signal, computed, ViewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatPaginator, MatPaginatorModule } from '@angular/material/paginator';
import { MatSelectModule } from '@angular/material/select';
import { MatSort, MatSortModule } from '@angular/material/sort';
import { MatTable, MatTableDataSource, MatTableModule } from '@angular/material/table';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { ChartData, ChartOptions } from 'chart.js';
import { BaseChartDirective } from 'ng2-charts';
import { finalize, switchMap } from 'rxjs';
import { Position, PositionList, PositionStatus } from '@investments_models/Position';
import { MarketQuoteService } from '@investments_services/market-quote.service';
import { PositionService } from '@investments_services/position.service';
import {
  COMPOSITION_EDITOR_DIALOG_CONFIG,
  InvestmentCompositionEditorComponent,
  InvestmentCompositionEditorData,
} from '../investment-composition-editor/investment-composition-editor.component';
import { PurchaseHistoryDialogComponent } from './purchase-history-dialog.component';

registerLocaleData(localeEs);

@Component({
  selector: 'app-investments-dashboard',
  standalone: true,
  imports: [
    CurrencyPipe, DatePipe, DecimalPipe, TranslateModule, MatButtonModule, MatCardModule, MatFormFieldModule,
    MatIconModule, MatInputModule, MatPaginatorModule, MatSelectModule, MatSortModule, MatTableModule,
    BaseChartDirective,
  ],
  templateUrl: './investments-dashboard.component.html',
  styleUrl: './investments-dashboard.component.css',
})
export class InvestmentsDashboardComponent implements OnInit {
  private readonly positions = inject(PositionService);
  private readonly market = inject(MarketQuoteService);
  private readonly dialog = inject(MatDialog);
  private readonly destroyRef = inject(DestroyRef);
  readonly translate = inject(TranslateService);

  readonly columns = ['expand', 'name', 'category_name', 'units', 'avg_price', 'last_price', 'value', 'net_contributed', 'unrealized_pl', 'status', 'actions'];
  readonly dataSource = new MatTableDataSource<Position>();
  readonly listing = signal<PositionList | null>(null);
  readonly busy = signal(false);
  readonly error = signal('');
  readonly query = signal('');
  readonly category = signal('');
  readonly status = signal<PositionStatus | ''>('');
  readonly showClosed = signal(false);
  readonly expanded = signal<number | null>(null);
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

  private readonly filtered = computed(() => {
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

  readonly isDetailRow = (_index: number, row: Position): boolean =>
    row.investment_id === this.expanded() && (row.has_members === true || row.has_composition);

  @ViewChild(MatTable) private table?: MatTable<Position>;

  @ViewChild(MatPaginator) set paginator(paginator: MatPaginator | undefined) {
    this.dataSource.paginator = paginator ?? null;
  }

  @ViewChild(MatSort) set sort(sort: MatSort | undefined) {
    this.dataSource.sort = sort ?? null;
  }

  constructor() {
    effect(() => {
      this.dataSource.data = this.filtered();
      this.dataSource.paginator?.firstPage();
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
    this.table?.renderRows();
  }

  sortedComposition(row: Position) {
    return row.composition.toSorted((a, b) => this.componentSort() === 'name'
      ? a.name.localeCompare(b.name) : b.weight - a.weight);
  }

  editComposition(row: Position): void {
    const dialogRef = this.dialog.open<InvestmentCompositionEditorComponent, InvestmentCompositionEditorData, boolean>(
      InvestmentCompositionEditorComponent, {
        data: { instrumentId: row.instrument_id ?? null, investmentName: row.name },
        ...COMPOSITION_EDITOR_DIALOG_CONFIG,
      },
    );
    dialogRef.afterClosed().pipe(takeUntilDestroyed(this.destroyRef)).subscribe(changed => {
      if (changed) this.load();
    });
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
