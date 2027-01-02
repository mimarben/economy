import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MATERIAL_ANIMATIONS } from '@angular/material/core';
import { MatDialog } from '@angular/material/dialog';
import { of } from 'rxjs';
import { CurrencyEnum } from '@app/core/const/Currency.enum';
import { ToastService } from '@core_services/toast.service';
import { provideTranslateService } from '@ngx-translate/core';
import { Instrument } from '@investments_models/Instrument';
import { InvestmentBase as Investment } from '@investments_models/InvestmentBase';
import { InvestmentInstrument } from '@investments_models/InvestmentInstrument';
import { InvestmentsComponent } from './investments.component';
import { InvestmentInstrumentDialogComponent } from './investment-instrument-dialog.component';

describe('InvestmentsComponent', () => {
  let fixture: ComponentFixture<InvestmentsComponent>;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [InvestmentsComponent],
      providers: [
        provideHttpClient(), provideHttpClientTesting(), provideTranslateService(),
        { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
        { provide: ToastService, useValue: jasmine.createSpyObj('ToastService', ['showToast', 'showError']) },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    spyOn(InvestmentsComponent.prototype, 'ngOnInit');
    fixture = TestBed.createComponent(InvestmentsComponent);
  });

  afterEach(() => http.verify());

  it('loads and shows investments', () => {
    expect(fixture.componentInstance).toBeTruthy();
  });

  it('exposes attached instruments as expandable tree children', () => {
    const component = fixture.componentInstance;
    const investment = { id: 23, description: 'Portfolio' } as Investment;
    const instrument: InvestmentInstrument = {
      id: 7,
      investment_id: 23,
      instrument_id: 3,
      units: 2,
    };
    component.investments.set([investment]);
    component.instrumentsByInvestment.set({ 23: [instrument] });

    const children = component.treeConfig.getChildren(investment);
    expect(children).toHaveSize(1);
    expect(children[0]).toBe(instrument);
  });

  it('shows the net contributed amount returned for an investment', () => {
    const component = fixture.componentInstance;
    (component.ngOnInit as jasmine.Spy).and.callThrough();
    fixture.detectChanges();
    http.expectOne('/api/investments').flush({ response: [{
      id: 23, description: 'Portfolio', currency: 'EUR', account_id: 1, category_id: 1,
    }] });
    http.expectOne('/api/meta/investment').flush({ fields: [] });
    http.expectOne('/api/accounts').flush({ response: [] });
    http.expectOne('/api/investment_categories').flush({ response: [] });
    http.expectOne('/api/instruments').flush({ response: [] });
    http.expectOne('/api/positions').flush({ response: {
      positions: [{ investment_id: 23, net_contributed: 1180 }],
    } });
    http.expectOne('/api/investments/23/instruments').flush({ response: [] });
    expect(component.rootInvestments()[0].net_contributed).toBe(1180);
    expect(component.columns().some(column => column.field === 'net_contributed')).toBeTrue();
  });

  it('shows movement-derived values when market values are unavailable', () => {
    const component = fixture.componentInstance;
    component.rootInvestments.set([{
      id: 23,
      currency: CurrencyEnum.EUR,
    } as Investment]);
    component.expanded.set(23);
    component.instrumentsByInvestment.set({
      23: [{
        id: 1,
        investment_id: 23,
        units: 2,
        price_per_unit: 12.5,
        total: 25,
        percentage: 100,
        market_price: null,
        market_total: null,
        market_percentage: null,
      }],
    });

    fixture.detectChanges();

    const cells = fixture.nativeElement.querySelectorAll('.instruments-table tbody tr td');
    expect(cells[0].textContent.trim()).toBe('—');
    expect(cells[2].textContent.trim()).toBe('12.50');
    expect(cells[3].textContent.trim()).toContain('25.00');
    expect(cells[4].textContent.trim()).toBe('100.00%');
  });

  it('falls back to the stored identifiers when the leg has no catalogue instrument', () => {
    const component = fixture.componentInstance;
    component.rootInvestments.set([{
      id: 23,
      currency: CurrencyEnum.EUR,
    } as Investment]);
    component.expanded.set(23);
    component.instrumentsByInvestment.set({
      23: [{
        id: 4,
        investment_id: 23,
        isin: 'ES0123456789',
        ticker: 'SAN',
        market: 'XMAD',
        units: 10,
      }],
    });

    fixture.detectChanges();

    const cell = fixture.nativeElement.querySelector('.instruments-table tbody tr td');
    expect(cell.querySelector('.instrument-name').textContent.trim()).toBe('SAN');
    expect(cell.querySelector('.instrument-ids').textContent.trim()).toBe('ES0123456789 · SAN · XMAD');
  });

  it('shows the instrument name with its identifiers in one column', () => {
    const component = fixture.componentInstance;
    component.instrumentMap = {
      3: {
        id: 3,
        name: 'Vanguard FTSE All-World UCITS ETF Accumulated',
        asset_class: 'ETF',
        currency: CurrencyEnum.EUR,
        isin: 'IE00B3RBWM25',
        ticker: 'VWCE',
        exchange: 'XETR',
      },
    };
    component.rootInvestments.set([{
      id: 23,
      currency: CurrencyEnum.EUR,
    } as Investment]);
    component.expanded.set(23);
    component.instrumentsByInvestment.set({
      23: [{ id: 9, investment_id: 23, instrument_id: 3, units: 1 }],
    });

    fixture.detectChanges();

    const cell = fixture.nativeElement.querySelector('.instruments-table tbody tr td');
    expect(cell.querySelector('.instrument-name').textContent.trim())
      .toBe('Vanguard FTSE All-World UCITS ETF Accumulated');
    expect(cell.querySelector('.instrument-ids').textContent.trim())
      .toBe('IE00B3RBWM25 · VWCE · XETR');
  });

  it('only offers catalog instruments not already attached to this investment', () => {
    const component = fixture.componentInstance;
    const makeInstrument = (id: number, name: string): Instrument => ({
      id,
      name,
      asset_class: 'ETF',
      currency: 'EUR',
    });
    const attached: InvestmentInstrument = {
      id: 20,
      investment_id: 7,
      instrument_id: 1,
      units: 2,
    };

    component.instrumentMap = {
      1: makeInstrument(1, 'Existing'),
      2: makeInstrument(2, 'Available'),
    };
    component.instrumentsByInvestment.set({ 7: [attached] });

    expect(component.availableInstrumentOptions(7).map(option => option.value)).toEqual([2]);
    expect(component.availableInstrumentOptions(7, attached).map(option => option.value)).toEqual([1, 2]);
    expect(component.availableInstrumentOptions(8).map(option => option.value)).toEqual([1, 2]);
  });

  it('associates a catalog instrument without asking for units or price', () => {
    const component = fixture.componentInstance;
    const dialog = fixture.debugElement.injector.get(MatDialog);
    const open = spyOn(dialog, 'open').and.returnValue({
      afterClosed: () => of(null),
    } as never);

    component.addInstrument({ id: 7 } as Investment);

    const [dialogComponent, dialogConfig] = open.calls.mostRecent().args;
    expect(dialogComponent).toBe(InvestmentInstrumentDialogComponent);
    expect(dialogConfig?.data).toEqual(jasmine.objectContaining({
      title: 'dialogs.new_investment_instrument',
      selectedInstrumentId: null,
      instruments: [],
    }));
  });

  it('saves the selected catalog instrument and reloads the assignment', () => {
    const component = fixture.componentInstance;
    spyOn(fixture.debugElement.injector.get(MatDialog), 'open').and.returnValue({
      afterClosed: () => of({ instrument_id: 2 }),
    } as never);

    component.addInstrument({ id: 7 } as Investment);

    const post = http.expectOne({ method: 'POST', url: '/api/investments/7/instruments' });
    expect(post.request.body).toEqual({ investment_id: 7, instrument_id: 2 });
    const assignment: InvestmentInstrument = { id: 20, investment_id: 7, instrument_id: 2, units: 0 };
    post.flush({ response: assignment }, { status: 201, statusText: 'Created' });
    http.expectOne({ method: 'GET', url: '/api/investments/7/instruments' })
      .flush({ response: [assignment] });

    expect(component.getInstruments(7)).toEqual([assignment]);
  });
});
