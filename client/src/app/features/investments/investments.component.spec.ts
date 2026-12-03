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

    const dialogData = open.calls.mostRecent().args[1]?.data as {
      fields: { key: string }[];
      initialData: Record<string, unknown>;
    };
    expect(dialogData.fields.map(field => field.key)).toEqual(['instrument_id']);
    expect(dialogData.initialData).toEqual({ instrument_id: null });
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