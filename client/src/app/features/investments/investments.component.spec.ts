import { HarnessLoader } from '@angular/cdk/testing';
import { TestbedHarnessEnvironment } from '@angular/cdk/testing/testbed';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatButtonHarness } from '@angular/material/button/testing';
import { MATERIAL_ANIMATIONS } from '@angular/material/core';
import { MatDialogHarness } from '@angular/material/dialog/testing';
import { MatInputHarness } from '@angular/material/input/testing';
import { MatSelectHarness } from '@angular/material/select/testing';
import { CurrencyEnum } from '@app/core/const/Currency.enum';
import { ToastService } from '@core_services/toast.service';
import { provideTranslateService, TranslateService } from '@ngx-translate/core';
import { InvestmentsComponent } from './investments.component';

describe('Managing composition from an investment', () => {
  const investment = {
    id: 8, description: 'Portfolio', instrument_id: 23, currency: CurrencyEnum.EUR,
    account_id: 1, category_id: 1,
  };
  let fixture: ComponentFixture<InvestmentsComponent>;
  let http: HttpTestingController;
  let root: HarnessLoader;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [InvestmentsComponent],
      providers: [
        provideHttpClient(), provideHttpClientTesting(), provideTranslateService(),
        { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
        { provide: ToastService, useValue: jasmine.createSpyObj('ToastService', ['showToast', 'showError']) },
      ],
    });
    const translate = TestBed.inject(TranslateService);
    translate.setTranslation('en', {
      common: { save: 'Save' },
      investments_dashboard: {
        composition: {
          add_existing: 'Add existing instrument',
          link_instrument_first: 'Link the main instrument first.',
          load_error: 'Could not load the composition.',
        },
      },
    });
    translate.use('en');
    http = TestBed.inject(HttpTestingController);
    spyOn(InvestmentsComponent.prototype, 'ngOnInit');
    fixture = TestBed.createComponent(InvestmentsComponent);
    root = TestbedHarnessEnvironment.documentRootLoader(fixture);
  });

  afterEach(() => http.verify());

  it('loads and saves existing instruments using the linked instrument, not the position ID', async () => {
    fixture.componentInstance.manageComposition(investment);
    http.expectOne({ method: 'GET', url: '/api/instruments/23/composition' }).flush({
      response: [{ component_instrument_id: 24, weight: 60, valid_from: '2026-01-01' }],
    });
    http.expectOne('/api/instruments').flush({
      response: [
        { id: 23, name: 'Portfolio', isin: null },
        { id: 24, name: 'First fund', isin: 'IE00BYX2JD69' },
        { id: 25, name: 'Second fund', isin: 'LU0389811539' },
        { id: 26, name: 'Another eligible fund', isin: 'IE0032126645' },
      ],
    });

    const dialog = await root.getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatButtonHarness.with({ text: /Add existing instrument/ }))).click();
    const selects = await dialog.getAllHarnesses(MatSelectHarness);
    expect(await selects[0].getValueText()).toBe('First fund');
    await selects[1].open();
    expect(await selects[1].getOptions({ text: /Portfolio/ })).toHaveSize(0);
    await (await selects[1].getOptions({ text: 'Another eligible fund' }))[0].click();
    const weights = await dialog.getAllHarnesses(MatInputHarness.with({ selector: 'input[type="number"]' }));
    await weights[1].setValue('40');
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'Save' }))).click();

    const save = http.expectOne({ method: 'PUT', url: '/api/instruments/23/composition' });
    expect(save.request.body).toEqual({
      items: [
        { component_instrument_id: 24, weight: 60, note: null },
        { component_instrument_id: 26, weight: 40, note: null },
      ],
      valid_from: '2026-01-01',
      allow_incomplete: false,
    });
    save.flush({ response: { instrument_id: 23 } });
  });

  it('explains why editing is unavailable when the position has no linked instrument', async () => {
    fixture.componentInstance.manageComposition({ ...investment, instrument_id: null });
    const dialog = await root.getHarness(MatDialogHarness);
    expect(await dialog.getContentText()).toContain('Link the main instrument first.');
    expect(await dialog.hasHarness(MatButtonHarness.with({ text: 'Save' }))).toBeFalse();
  });

  it('does not offer an empty editor when loading the current composition fails', async () => {
    fixture.componentInstance.manageComposition(investment);
    http.expectOne('/api/instruments').flush({ response: [] });
    http.expectOne('/api/instruments/23/composition')
      .flush(null, { status: 404, statusText: 'Not Found' });
    const dialog = await root.getHarness(MatDialogHarness);
    expect(await dialog.getContentText()).toContain('Could not load the composition.');
    expect(await dialog.hasHarness(MatButtonHarness.with({ text: /Add existing instrument/ }))).toBeFalse();
  });
});
