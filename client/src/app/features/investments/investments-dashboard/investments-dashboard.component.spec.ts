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
});
