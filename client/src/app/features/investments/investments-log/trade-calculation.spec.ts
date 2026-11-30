import { HarnessLoader } from '@angular/cdk/testing';
import { TestbedHarnessEnvironment } from '@angular/cdk/testing/testbed';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { FormControl, FormGroup } from '@angular/forms';
import { MatButtonHarness } from '@angular/material/button/testing';
import { MATERIAL_ANIMATIONS } from '@angular/material/core';
import { MatDialogHarness } from '@angular/material/dialog/testing';
import { MatInputHarness } from '@angular/material/input/testing';
import { MatSelectHarness } from '@angular/material/select/testing';
import { provideTranslateService, TranslateService } from '@ngx-translate/core';
import { ToastService } from '@core_services/toast.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { InvestmentsLogComponent } from './investments-log.component';
import { withTradeCalculation } from './trade-calculation';

describe('Investment log calculation', () => {
  function createForm(action = 'buy') {
    const form = new FormGroup({
      action: new FormControl(action),
      quantity: new FormControl<number | null>(null),
      price_per_unit: new FormControl<number | null>(null),
      invested_amount: new FormControl<number | null>(null),
      fees: new FormControl<number | null>(null),
    });

    const fields: FormFieldConfig[] = Object.keys(form.controls).map(key => ({
      key, label: key, type: key === 'action' ? 'select' : 'number',
    }));
    for (const field of withTradeCalculation(fields)) {
      form.get(field.key)?.valueChanges.subscribe(value => field.onChange?.(value, form));
    }
    return form.controls;
  }

  it('calculates the total in cents, follows fee changes, and allows an exact total from the statement', () => {
    const fields = createForm();
    fields.quantity.setValue(3);
    fields.price_per_unit.setValue(0.335);
    expect(fields.invested_amount.value).toBe(1.01);
    fields.fees.setValue(1);
    expect(fields.invested_amount.value).toBe(2.01);

    fields.invested_amount.setValue(null);
    fields.invested_amount.setValue(2);
    fields.fees.setValue(1.01);
    expect(fields.invested_amount.value).toBe(2);
  });

  it('derives price from the purchase total less fees and clears the result for an impossible total', () => {
    const fields = createForm();
    fields.fees.setValue(1);
    fields.invested_amount.setValue(101);
    fields.quantity.setValue(3);
    expect(fields.price_per_unit.value).toBe(33.33333333);
    fields.invested_amount.setValue(1);
    expect(fields.price_per_unit.value).toBeNull();
  });

  it('derives units from sale proceeds plus fees and stops applying trade calculations on hold', () => {
    const fields = createForm('sell');
    fields.fees.setValue(1);
    fields.invested_amount.setValue(19);
    fields.price_per_unit.setValue(100_000_000);
    expect(fields.quantity.value).toBe(0.0000002);

    fields.action.setValue('hold');
    fields.fees.setValue(2);
    expect(fields.quantity.value).toBeNull();
  });

  function createLogFixture(investments: object[] = []) {
    TestBed.configureTestingModule({
      imports: [InvestmentsLogComponent],
      providers: [
        provideHttpClient(), provideHttpClientTesting(), provideTranslateService(),
        { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
        { provide: ToastService, useValue: jasmine.createSpyObj('ToastService', ['showToast']) },
      ],
    });
    const translate = TestBed.inject(TranslateService);
    translate.setTranslation('es', {
      dialogs: { new_investment_log: 'Nuevo movimiento de inversión' },
      investments_log: { contribution: 'Aportación' },
    });
    translate.use('es');
    const fixture = TestBed.createComponent(InvestmentsLogComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/investment_logs').flush({ response: [] });
    http.expectOne('/api/investments').flush({ response: investments });
    http.expectOne('/api/meta/investment-log').flush({
      fields: [
        ...(investments.length ? [{ key: 'investment_id', type: 'select', relation: 'investment', required: true }] : []),
        { key: 'action', type: 'select', required: true, options: [{ value: 'buy' }, { value: 'deposit' }] },
        ...['quantity', 'price_per_unit', 'fees', 'invested_amount'].map(key => ({ key, type: 'number' })),
      ],
    });
    return { fixture, http };
  }

  function openLogDialog() {
    const { fixture, http } = createLogFixture();
    fixture.componentInstance.add();
    const root: HarnessLoader = TestbedHarnessEnvironment.documentRootLoader(fixture);
    return { root, http };
  }

  it('buys a portfolio fund identified by ISIN using the same dialog and endpoint as a direct position', async () => {
    const { fixture, http } = createLogFixture([
      { id: 23, description: 'Cartera de prueba' },
      { id: 24, description: 'Fondo de prueba', parent_investment_id: 23, isin: 'IE0032126645' },
    ]);
    fixture.componentInstance.add();
    const dialog = await TestbedHarnessEnvironment.documentRootLoader(fixture).getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatSelectHarness.with({ selector: '#investment_id' }))).clickOptions({
      text: 'Cartera de prueba · Fondo de prueba · IE0032126645',
    });
    await (await dialog.getHarness(MatSelectHarness.with({ selector: '#action' }))).clickOptions({ text: 'enum.action.buy' });
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#quantity' }))).setValue('2.125');
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#price_per_unit' }))).setValue('10.5');
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'common.save' }))).click();
    const request = http.expectOne({ method: 'POST', url: '/api/investment_logs' });
    expect(request.request.body).toEqual(jasmine.objectContaining({
      investment_id: 24, action: 'buy', invested_amount: 22.31,
    }));
    request.flush({ response: { ...request.request.body, id: 1 } });
    http.verify();
  });

  it('uses the localized title and updates the amount in the actual new movement dialog', async () => {
    const { root, http } = openLogDialog();
    const dialog = await root.getHarness(MatDialogHarness);
    expect(await dialog.getTitleText()).toBe('Nuevo movimiento de inversión');
    await (await dialog.getHarness(MatSelectHarness)).clickOptions({ text: 'enum.action.buy' });
    for (const [id, value] of [['quantity', '2'], ['price_per_unit', '10'], ['fees', '1.25']]) {
      await (await dialog.getHarness(MatInputHarness.with({ selector: `#${id}` }))).setValue(value);
    }
    const amount = await dialog.getHarness(MatInputHarness.with({ selector: '#invested_amount' }));
    expect(await amount.getValue()).toBe('21.25');
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#fees' }))).setValue('');
    expect(await amount.getValue()).toBe('20');
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'common.save' }))).click();
    const request = http.expectOne({ method: 'POST', url: '/api/investment_logs' });
    expect(request.request.body).toEqual(jasmine.objectContaining({ invested_amount: 20, fees: null }));
    request.flush({ response: { ...request.request.body, quantity: 2, price_per_unit: 10 } });
    http.verify();
  });

  it('sends an Aportación with only the invested amount, without deriving a unit price', async () => {
    const { root, http } = openLogDialog();
    const dialog = await root.getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatSelectHarness)).clickOptions({ text: 'Aportación' });
    const amount = await dialog.getHarness(MatInputHarness.with({ selector: '#invested_amount' }));
    await amount.setValue('1200.50');
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'common.save' }))).click();
    const request = http.expectOne({ method: 'POST', url: '/api/investment_logs' });
    expect(request.request.body).toEqual(jasmine.objectContaining({
      action: 'deposit', invested_amount: '1200.50',
    }));
    expect(request.request.body.quantity).toBeFalsy();
    expect(request.request.body.price_per_unit).toBeFalsy();
    request.flush({ response: request.request.body });
    http.verify();
  });
});
