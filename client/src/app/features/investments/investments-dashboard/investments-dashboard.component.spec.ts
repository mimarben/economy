import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideTranslateService, TranslateService } from '@ngx-translate/core';
import { InvestmentsDashboardComponent } from './investments-dashboard.component';

describe(InvestmentsDashboardComponent.name, () => {
  it('shows a single portfolio total with its fund units, average and invested amount underneath', async () => {
    TestBed.configureTestingModule({
      imports: [InvestmentsDashboardComponent],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideTranslateService()],
    });
    const translate = TestBed.inject(TranslateService);
    translate.setTranslation('es', {
      investments_dashboard: {
        group: { funds: 'Fondos de la cartera', units: 'Participaciones', average: 'Coste medio', invested: 'Invertido' },
      },
    });
    translate.use('es');
    const fixture = TestBed.createComponent(InvestmentsDashboardComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    const common = { currency: 'EUR', position_status: 'ACTIVE', composition: [], valuation_source: 'bank' };
    http.expectOne('/api/positions').flush({
      response: {
        totals: [],
        positions: [
          { ...common, investment_id: 23, name: 'Cartera Red', has_members: true, cash_in: 47743.08, value: 52307.80 },
          {
            ...common, investment_id: 24, parent_investment_id: 23, name: 'Fondo de prueba', isin: 'IE0032126645',
            units: 199.96, avg_price: 74.220895, cash_in: 14841.01, value: 16312.06,
          },
        ],
      },
    });
    await fixture.whenStable();
    fixture.detectChanges();

    const view: HTMLElement = fixture.nativeElement;
    const group: HTMLElement = view.querySelector('[role="region"][aria-label="Cartera Red"]')!;
    expect(view.querySelectorAll('tr.mat-mdc-row').length).toBe(2);
    expect(view.textContent).toContain('52.307,80');
    expect(group.textContent).toContain('IE0032126645');
    expect(group.textContent).toContain('199,96');
    expect(group.textContent).toContain('74,22');
    expect(group.textContent).toContain('14.841,01');
    expect(group.textContent).not.toContain('%');
    http.verify();
  });

  it('aligns numeric headers and shows an unsupported product manual valuation as its main value', async () => {
    TestBed.configureTestingModule({
      imports: [InvestmentsDashboardComponent],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideTranslateService()],
    });
    const translate = TestBed.inject(TranslateService);
    translate.setTranslation('en', {
      investments_dashboard: {
        latest_price: 'Latest quote',
        kpi: { market_value: 'Market value', manual_value: 'Recorded value' },
        col: { units: 'Units', contributed: 'Contributed', unrealized_pl: 'Unrealized P/L' },
        status: { unavailable: 'No quote' },
        manual_quote_required: 'No online coverage. Record a manual valuation in movements.',
      },
    });
    translate.use('en');
    const fixture = TestBed.createComponent(InvestmentsDashboardComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/positions').flush({
      response: {
        totals: [],
        positions: [{
          investment_id: 35,
          name: 'Plan NARANJA 2040',
          currency: 'EUR',
          position_status: 'ACTIVE',
          composition: [],
          valuation_source: 'bank',
          value: 5200,
          bank_value: 5200,
          bank_date: '2026-12-01',
          quote_status: 'unavailable',
          cash_in: 5000,
          cash_out: 0,
          net_contributed: 5000,
          last_price: null,
          units: 190,
          avg_price: 26.3158,
        }],
      },
    });
    await fixture.whenStable();
    fixture.detectChanges();

    const view: HTMLElement = fixture.nativeElement;
    const numericHeaders = Array.from(view.querySelectorAll('th.numeric'));
    const row = view.querySelector('tr.mat-mdc-row')!;
    expect(numericHeaders.length).toBe(6);
    expect(view.querySelector('th.mat-column-net_contributed + th.mat-column-value')).not.toBeNull();
    expect(row.textContent).toContain('5,200.00 EUR');
    expect(row.textContent).toContain('Recorded value');
    expect(row.textContent).toContain('No online coverage');
    http.verify();
  });
});
