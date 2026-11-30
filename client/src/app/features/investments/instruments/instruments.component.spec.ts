import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestbedHarnessEnvironment } from '@angular/cdk/testing/testbed';
import { HarnessLoader } from '@angular/cdk/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatButtonHarness } from '@angular/material/button/testing';
import { MATERIAL_ANIMATIONS } from '@angular/material/core';
import { MatDialogHarness } from '@angular/material/dialog/testing';
import { MatInputHarness } from '@angular/material/input/testing';
import { MatSelectHarness } from '@angular/material/select/testing';
import { provideTranslateService, TranslateService } from '@ngx-translate/core';
import { ToastService } from '@core_services/toast.service';
import { InstrumentsComponent } from './instruments.component';

describe(InstrumentsComponent.name, () => {
  let fixture: ComponentFixture<InstrumentsComponent>;
  let http: HttpTestingController;
  let root: HarnessLoader;
  let toasts: jasmine.SpyObj<ToastService>;

  function loadInstrument(categoryId: number | null): void {
    fixture.detectChanges();
    http.expectOne('/api/instruments').flush({
      response: [{ id: 8, name: 'Instrument before edit', category_id: categoryId }],
    });
    http.expectOne('/api/investment_categories').flush({
      response: [{ id: 2, name: 'Funds' }],
    });
    http.expectOne('/api/meta/instrument').flush({
      fields: [
        { key: 'name', type: 'text', required: true },
        { key: 'category_id', type: 'select', relation: 'investment-category' },
      ],
    });
  }

  beforeEach(() => {
    toasts = jasmine.createSpyObj<ToastService>('ToastService', ['error', 'success', 'showToast', 'showError']);
    TestBed.configureTestingModule({
      imports: [InstrumentsComponent],
      providers: [
        provideHttpClient(), provideHttpClientTesting(), provideTranslateService(),
        { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
        { provide: ToastService, useValue: toasts },
      ],
    });
    const translate = TestBed.inject(TranslateService);
    translate.setTranslation('en', { common: { edit: 'Edit', delete: 'Delete', cancel: 'Cancel', save: 'Save' }, labels: { none: 'None' } });
    translate.use('en');
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(InstrumentsComponent);
    root = TestbedHarnessEnvironment.documentRootLoader(fixture);
  });

  afterEach(() => http.verify());

  for (const categoryId of [null, 2]) {
    it(`saves the correct row with no category (initial category: ${categoryId})`, async () => {
      loadInstrument(categoryId);
      await (await root.getHarness(MatButtonHarness.with({ selector: '[aria-label="Edit"]' }))).click();
      const dialog = await root.getHarness(MatDialogHarness);
      await (await dialog.getHarness(MatInputHarness)).setValue('Edited instrument');
      if (categoryId !== null) {
        await (await dialog.getHarness(MatSelectHarness)).clickOptions({ text: 'None' });
      }
      await (await dialog.getHarness(MatButtonHarness.with({ text: 'Save' }))).click();

      const update = http.expectOne({ method: 'PATCH', url: '/api/instruments/8' });
      expect(update.request.body).toEqual(jasmine.objectContaining({ name: 'Edited instrument', category_id: null }));
      update.flush({ response: { id: 8, name: 'Edited instrument', category_id: null } });
      expect(fixture.componentInstance.instruments[0].name).toBe('Edited instrument');
    });
  }

  it('only deletes after confirmation and keeps the row when the API reports a conflict', async () => {
    loadInstrument(null);
    const open = await root.getHarness(MatButtonHarness.with({ selector: '[aria-label="Delete"]' }));
    await open.click();
    let dialog = await root.getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'Cancel' }))).click();
    http.expectNone('/api/instruments/8');

    await open.click();
    dialog = await root.getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'Delete' }))).click();
    http.expectOne({ method: 'DELETE', url: '/api/instruments/8' })
      .flush({ response: 'INSTRUMENT_IN_USE' }, { status: 409, statusText: 'Conflict' });
    expect(toasts.showError).toHaveBeenCalled();
    expect(fixture.componentInstance.instruments.length).toBe(1);

    await open.click();
    dialog = await root.getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'Delete' }))).click();
    http.expectOne({ method: 'DELETE', url: '/api/instruments/8' })
      .flush(null, { status: 204, statusText: 'No Content' });
    expect(fixture.componentInstance.instruments).toEqual([]);
  });
});
