import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject, LOCALE_ID, signal } from '@angular/core';
import { toObservable, toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { ChartData, ChartOptions, Point } from 'chart.js';
import { BaseChartDirective } from 'ng2-charts';
import { catchError, map, of, startWith, switchMap } from 'rxjs';
import { MarketDailyClose } from '@investments_models/MarketQuotes';
import { MarketQuoteService } from '@investments_services/market-quote.service';
import { PositionService } from '@investments_services/position.service';

interface PurchaseHistoryData {
  investmentId: number;
  name: string;
}

@Component({
  selector: 'app-purchase-history-dialog',
  standalone: true,
  imports: [DatePipe, DecimalPipe, MatButtonModule, MatDialogModule, TranslateModule, BaseChartDirective],
  template: `
    <h2 mat-dialog-title>{{ 'investments_dashboard.purchases' | translate }} · {{ data.name }}</h2>
    <mat-dialog-content>
      @if (detail(); as position) {
        <dl class="grid gap-3 sm:grid-cols-3">
          <div>
            <dt>{{ 'investments_dashboard.avg_price' | translate }}</dt>
            <dd>
              @if (position.avg_price != null) {
                {{ position.avg_price | number:'1.2-8' }} {{ position.currency }}
              } @else { — }
            </dd>
          </div>
          <div>
            <dt>{{ 'investments_dashboard.latest_price' | translate }}</dt>
            <dd>
              @if (position.last_price != null) {
                {{ position.last_price | number:'1.2-8' }} {{ position.quote_currency }}
              } @else { — }
            </dd>
            <dd>{{ position.quoted_at | date:'mediumDate':'+0000' }} {{ position.quote_source }}</dd>
            @if (position.quote_status !== 'ok') {
              <dd>{{ 'investments_dashboard.status.' + position.quote_status | translate }}</dd>
            }
          </div>
          <div>
            <dt>{{ 'investments_dashboard.kpi.market_value' | translate }}</dt>
            <dd>
              @if (position.valuation_source === 'market' && position.value != null) {
                {{ position.value | number:'1.2-2' }} {{ position.currency }}
              } @else { — }
            </dd>
            @if (position.bank_value != null) {
              <dt>{{ 'investments_dashboard.kpi.manual_value' | translate }}</dt>
              <dd>{{ position.bank_value | number:'1.2-2' }} {{ position.currency }} · {{ position.bank_date | date:'mediumDate' }}</dd>
            }
          </div>
        </dl>

        @if (canReadCloses()) {
          <div class="mt-4 flex flex-wrap items-center justify-between gap-2">
            <h3>{{ 'investments_dashboard.daily_closes_period' | translate }}</h3>
            @if (position.ticker && position.exchange) {
              <button type="button" mat-stroked-button (click)="refreshCloses()"
                [disabled]="!marketHistory() || marketHistory()?.loading">
                {{ 'investments_dashboard.backfill_closes' | translate }}
              </button>
            }
          </div>
          @if (marketHistory()?.loading) {
            <p role="status">{{ 'investments_dashboard.loading' | translate }}</p>
          }
          @if (marketHistory()?.error) {
            <p role="alert">{{ 'investments_dashboard.closes_error' | translate }}</p>
          } @else if (marketHistory() && !marketHistory()?.loading && !closes().length) {
            <p>{{ 'investments_dashboard.closes_empty' | translate }}</p>
          }
        } @else if (position.isin || position.ticker) {
          <p class="mt-4">{{ 'investments_dashboard.closes_listing_required' | translate }}</p>
        }

        @if (chart(); as history) {
          <figure class="mt-4">
            <div class="h-64">
              <canvas baseChart type="line" [data]="history" [options]="chartOptions" aria-hidden="true"></canvas>
            </div>
            <figcaption>{{ 'investments_dashboard.chart_caption' | translate }}</figcaption>
          </figure>
        }

        @if (closes().length) {
          <details class="mt-4">
            <summary>{{ 'investments_dashboard.daily_closes' | translate }} ({{ closes().length }})</summary>
            <div class="max-h-64 overflow-auto">
              <table class="w-full">
                <caption class="sr-only">{{ 'investments_dashboard.daily_closes' | translate }}</caption>
                <thead><tr>
                  <th scope="col">{{ 'investments_dashboard.date' | translate }}</th>
                  <th scope="col">{{ 'investments_dashboard.col.price' | translate }}</th>
                </tr></thead>
                <tbody>
                  @for (close of closes(); track close.day) {
                    <tr>
                      <td>{{ close.day | date:'mediumDate' }}</td>
                      <td>{{ close.price | number:'1.2-8' }} {{ close.currency }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          </details>
        }

        @if (buys().length) {
          <div class="mt-4 overflow-auto">
            <table class="w-full">
              <caption>{{ 'investments_dashboard.purchase_log' | translate }}</caption>
              <thead>
                <tr>
                  <th scope="col">{{ 'investments_dashboard.date' | translate }}</th>
                  <th scope="col">{{ 'investments_dashboard.col.units' | translate }}</th>
                  <th scope="col">{{ 'investments_dashboard.purchase_price' | translate }}</th>
                </tr>
              </thead>
              <tbody>
                @for (buy of buys(); track buy.id) {
                  <tr>
                    <td>{{ buy.date | date:'mediumDate' }}</td>
                    <td>{{ (buy.quantity | number:'1.0-8') ?? '—' }}</td>
                    <td>
                      @if (buy.price_per_unit != null) {
                        {{ buy.price_per_unit | number:'1.2-8' }} {{ buy.currency || position.currency }}
                      } @else { — }
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        } @else {
          <p class="mt-4">{{ 'investments_dashboard.no_purchases' | translate }}</p>
        }
      } @else if (detail() === null) {
        <p role="alert">{{ 'investments_dashboard.history_error' | translate }}</p>
      } @else {
        <p role="status">{{ 'investments_dashboard.loading' | translate }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close type="button">{{ 'investments_dashboard.close' | translate }}</button>
    </mat-dialog-actions>
  `,
  styles: `
    dd { font-variant-numeric: tabular-nums; margin: 0; }
    dt, caption { font-weight: 600; }
    th, td { padding: .5rem; border-bottom: 1px solid var(--mat-sys-outline-variant); text-align: start; white-space: nowrap; }
    figcaption { color: var(--mat-sys-on-surface-variant); }
  `,
})
export class PurchaseHistoryDialogComponent {
  readonly data = inject<PurchaseHistoryData>(MAT_DIALOG_DATA);
  private readonly positions = inject(PositionService);
  private readonly market = inject(MarketQuoteService);
  private readonly locale = inject(LOCALE_ID);
  private readonly translation = inject(TranslateService);
  private readonly labels = toSignal(this.translation.stream([
    'investments_dashboard.purchase_price', 'investments_dashboard.latest_price', 'investments_dashboard.daily_closes',
  ]));

  readonly detail = toSignal(this.positions.get(this.data.investmentId).pipe(
    map(({ response }) => response),
    catchError(() => of(null)),
  ));
  readonly buys = computed(() => this.detail()?.movements.filter(movement => movement.action === 'buy') ?? []);

  private readonly refresh = signal(0);
  private readonly savedCloses = signal<MarketDailyClose[]>([]);
  readonly canReadCloses = computed(() => {
    const position = this.detail();
    return !!(position?.instrument_id && position.isin && (
      (position.ticker && position.exchange)
      || (position.asset_class === 'FUND' && !position.ticker && !position.exchange)
    ));
  });
  private readonly historyRequest = computed(() => {
    const id = this.detail()?.instrument_id;
    return id && this.canReadCloses() ? { id, refresh: this.refresh() > 0 } : null;
  });
  readonly marketHistory = toSignal(toObservable(this.historyRequest).pipe(
    switchMap(request => {
      if (!request) return of(null);
      const end = new Date();
      const start = new Date(end.getTime() - 365 * 86_400_000);
      return this.market.getDailyCloses(request.id, start.toISOString().slice(0, 10), end.toISOString().slice(0, 10), request.refresh).pipe(
        map(({ response }) => {
          this.savedCloses.set(response);
          return { loading: false, error: false };
        }),
        catchError(() => of({ loading: false, error: true })),
        startWith({ loading: true, error: false }),
      );
    }),
  ));
  readonly closes = this.savedCloses.asReadonly();

  refreshCloses(): void {
    this.refresh.update(previous => previous + 1);
  }

  private readonly date = new Intl.DateTimeFormat(this.locale, { dateStyle: 'medium', timeZone: 'UTC' });

  readonly chart = computed<ChartData<'line', Point[]> | null>(() => {
    const position = this.detail();
    const labels = this.labels();
    if (!position || !labels) return null;

    const closes = this.closes().filter(close => close.currency === position.currency);
    if (position.parent_investment_id != null) {
      for (const movement of position.movements) {
        if (movement.action === 'hold' && movement.price_per_unit != null && movement.currency && movement.currency === position.currency
            && !closes.some(close => close.day === movement.date)) {
          closes.push({ day: movement.date, price: movement.price_per_unit, currency: movement.currency });
        }
      }
      closes.sort((a, b) => a.day.localeCompare(b.day));
    }
    const purchases: Point[] = [];
    for (const buy of this.buys()) {
      if (buy.price_per_unit != null && (!buy.currency || buy.currency === position.currency)) {
        purchases.push({ x: Date.parse(buy.date), y: buy.price_per_unit });
      }
    }

    const latest: Point[] = [];
    if (position.quote_status !== 'unavailable' && position.quote_currency === position.currency
        && position.last_price != null && position.quoted_at) {
      const timestamp = /(?:Z|[+-]\d{2}:\d{2})$/i.test(position.quoted_at) ? position.quoted_at : `${position.quoted_at}Z`;
      latest.push({ x: Date.parse(timestamp), y: position.last_price });
    }
    if (!purchases.length && !latest.length && !closes.length) return null;

    const datasets: ChartData<'line', Point[]>['datasets'] = [];
    if (closes.length) {
      datasets.push({
        label: labels['investments_dashboard.daily_closes'],
        data: closes.map(close => ({ x: Date.parse(close.day), y: close.price })),
        borderColor: '#1d4ed8',
        backgroundColor: '#1d4ed8',
        pointRadius: 2,
      });
    }
    if (purchases.length) {
      datasets.push({
        label: labels['investments_dashboard.purchase_price'],
        data: purchases,
        borderColor: '#4f46e5',
        backgroundColor: '#4f46e5',
        pointRadius: 4,
        showLine: false,
      });
    }
    if (latest.length) {
      datasets.push({
        label: labels['investments_dashboard.latest_price'],
        data: latest,
        borderColor: '#007b76',
        backgroundColor: '#007b76',
        pointStyle: 'triangle',
        pointRadius: 7,
        showLine: false,
      });
    }
    return { datasets };
  });

  readonly chartOptions: ChartOptions<'line'> = {
    responsive: true,
    maintainAspectRatio: false,
    scales: {
      x: { type: 'linear', ticks: { maxTicksLimit: 5, callback: value => this.date.format(Number(value)) } },
    },
    plugins: {
      tooltip: {
        callbacks: { title: items => items.length ? this.date.format(items[0].parsed.x ?? 0) : '' },
      },
    },
  };
}
