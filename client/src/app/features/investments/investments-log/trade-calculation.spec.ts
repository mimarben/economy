import { HarnessLoader } from '@angular/cdk/testing';
import { TestbedHarnessEnvironment } from '@angular/cdk/testing/testbed';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { FormControl, FormGroup } from '@angular/forms';
import { MatButtonHarness } from '@angular/material/button/testing';
import { MATERIAL_ANIMATIONS, provideNativeDateAdapter } from '@angular/material/core';
import { MatDialogHarness } from '@angular/material/dialog/testing';
import { MatInputHarness } from '@angular/material/input/testing';
import { MatSelectHarness } from '@angular/material/select/testing';
import { provideTranslateService, TranslateService } from '@ngx-translate/core';
import { ToastService } from '@core_services/toast.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { InvestmentsLogComponent } from './investments-log.component';
import { calculateTradeTotal, withTradeCalculation, withValuationCalculation } from './trade-calculation';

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

  it('calculates the position value from units and a manual NAV', () => {
    const form = new FormGroup({
      action: new FormControl('hold'),
      quantity: new FormControl<number | null>(189.150046),
      price_per_unit: new FormControl<number | null>(null),
      current_value: new FormControl<number | null>(null),
    });
    const fields: FormFieldConfig[] = Object.keys(form.controls).map(key => ({
      key, label: key, type: key === 'action' ? 'select' : 'number',
    }));
    for (const field of withValuationCalculation(fields)) {
      form.get(field.key)?.valueChanges.subscribe(value => field.onChange?.(value, form));
    }

    form.get('price_per_unit')?.setValue(27.152345);

    expect(form.get('current_value')?.value).toBe(5135.87);
  });

  it('calculates the total with three decimals and recalculates a manual total when fees change', () => {
    const fields = createForm();
    fields.quantity.setValue(3);
    fields.price_per_unit.setValue(0.335);
    expect(fields.invested_amount.value).toBe(1.005);
    fields.fees.setValue(1);
    expect(fields.invested_amount.value).toBe(2.005);

    fields.invested_amount.setValue(null);
    fields.invested_amount.setValue(2);
    fields.fees.setValue(1.01);
    expect(fields.invested_amount.value).toBe(2.015);
  });

  it('keeps the three decimals of a fund total instead of rounding to cents', () => {
    expect(calculateTradeTotal(36.55114187, 36.124)).toBe(1320.373);
  });

  it('always recalculates the total after units or price change', () => {
    const fields = createForm();
    fields.quantity.setValue(2);
    fields.price_per_unit.setValue(10);
    expect(fields.invested_amount.value).toBe(20);

    fields.invested_amount.setValue(25);
    fields.quantity.setValue(3);
    expect(fields.invested_amount.value).toBe(30);

    fields.invested_amount.setValue(50);
    fields.price_per_unit.setValue(12);
    expect(fields.invested_amount.value).toBe(36);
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

  it('derives units from the sale total less fees and stops applying trade calculations on hold', () => {
    const fields = createForm('sell');
    fields.fees.setValue(1);
    fields.invested_amount.setValue(21);
    fields.price_per_unit.setValue(100_000_000);
    expect(fields.quantity.value).toBe(0.0000002);

    fields.action.setValue('hold');
    fields.fees.setValue(2);
    expect(fields.quantity.value).toBeNull();
  });

  it('adds fees to sale totals and derives the price from the same total', () => {
    const total = createForm('sell');
    total.quantity.setValue(2);
    total.price_per_unit.setValue(10);
    total.fees.setValue(1);
    expect(total.invested_amount.value).toBe(21);
    total.fees.setValue(0);
    expect(total.invested_amount.value).toBe(20);

    const price = createForm('sell');
    price.fees.setValue(1);
    price.invested_amount.setValue(21);
    price.quantity.setValue(2);
    expect(price.price_per_unit.value).toBe(10);
  });

  function createLogFixture(
    investments: object[] = [],
    instruments: object[] = [],
    legs: Record<string, object[]> = {},
    logs: object[] = [],
    extraFields: object[] = [],
  ) {
    TestBed.configureTestingModule({
      imports: [InvestmentsLogComponent],
      providers: [
        provideHttpClient(), provideHttpClientTesting(), provideTranslateService(), provideNativeDateAdapter(),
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
    http.expectOne('/api/investment_logs').flush({ response: logs });
    http.expectOne('/api/investments').flush({ response: investments });
    http.expectOne('/api/instruments').flush({ response: instruments });
    http.expectOne('/api/meta/investment-log').flush({
      fields: [
        ...(investments.length ? [{ key: 'investment_id', type: 'select', relation: 'investment', required: true }] : []),
        ...(Object.values(legs).some(rows => rows.length)
          ? [{ key: 'investment_instrument_id', type: 'select', relation: 'investment-instrument' }]
          : []),
        { key: 'action', type: 'select', required: true, options: [
          { value: 'buy' }, { value: 'deposit' }, { value: 'hold' },
          { value: 'dividend' }, { value: 'interest' },
        ] },
        ...['quantity', 'price_per_unit', 'fees', 'invested_amount', 'current_value'].map(key => ({ key, type: 'number' })),
        ...extraFields,
      ],
    });
    if (investments.length) {
      http.expectOne(request => request.url === '/api/investments/instruments').flush({ response: legs });
    }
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
    ], [
      { id: 31, name: 'Fondo de prueba', isin: 'IE0032126645' },
    ], {
      24: [{ id: 41, investment_id: 24, instrument_id: 31, units: 0 }],
    });
    fixture.componentInstance.add();
    const dialog = await TestbedHarnessEnvironment.documentRootLoader(fixture).getHarness(MatDialogHarness);
    const investmentSelect = await dialog.getHarness(MatSelectHarness.with({ selector: '#investment_id' }));
    await investmentSelect.open();
    expect(await Promise.all((await investmentSelect.getOptions()).map(option => option.getText())))
      .toEqual(['Cartera de prueba']);
    await investmentSelect.clickOptions({ text: 'Cartera de prueba' });
    await (await dialog.getHarness(MatSelectHarness.with({ selector: '#investment_instrument_id' }))).clickOptions({
      text: 'Fondo de prueba · IE0032126645',
    });
    await (await dialog.getHarness(MatSelectHarness.with({ selector: '#action' }))).clickOptions({ text: 'enum.action.buy' });
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#quantity' }))).setValue('2.125');
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#price_per_unit' }))).setValue('10.5');
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'common.save' }))).click();
    const request = http.expectOne({ method: 'POST', url: '/api/investment_logs' });
    expect(request.request.body).toEqual(jasmine.objectContaining({
      investment_id: 24, investment_instrument_id: 41, action: 'buy', invested_amount: 22.313,
    }));
    request.flush({ response: { ...request.request.body, id: 1 } });
    http.verify();
  });

  it('opens a new movement ready to record a buy and without the origin field', async () => {
    const { fixture } = createLogFixture([], [], {}, [], [
      { key: 'origin', type: 'select', options: [{ value: 'manual' }, { value: 'provider' }] },
      { key: 'external_ref', type: 'text' },
    ]);
    fixture.componentInstance.add();
    const dialog = await TestbedHarnessEnvironment.documentRootLoader(fixture).getHarness(MatDialogHarness);

    expect(await (await dialog.getHarness(MatSelectHarness.with({ selector: '#action' }))).getValueText())
      .toBe('enum.action.buy');
    expect(document.querySelector('#origin')).toBeNull();
    expect(document.querySelector('#external_ref')).toBeNull();
  });

  it('offers dividend and interest movements for new investment log entries', async () => {
    const { root, http } = openLogDialog();
    const dialog = await root.getHarness(MatDialogHarness);
    const action = await dialog.getHarness(MatSelectHarness.with({ selector: '#action' }));

    await action.open();
    const options = await action.getOptions();
    expect(await Promise.all(options.map(option => option.getText())))
      .toContain('enum.action.dividend');
    expect(await Promise.all(options.map(option => option.getText())))
      .toContain('enum.action.interest');
    await action.clickOptions({ text: 'enum.action.dividend' });
    expect(await action.getValueText()).toBe('enum.action.dividend');
    expect(document.querySelector('#invested_amount')?.hasAttribute('required')).toBeTrue();
    const save = await dialog.getHarness(MatButtonHarness.with({ text: 'common.save' }));
    expect(await save.isDisabled()).toBeTrue();
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#invested_amount' }))).setValue('1328.27');
    expect(await save.isDisabled()).toBeFalse();

    http.verify();
  });

  it('only shows the current value field for a valuation movement', async () => {
    const { root } = openLogDialog();
    const dialog = await root.getHarness(MatDialogHarness);
    expect(document.querySelector('#current_value')?.closest('.field-container')?.hasAttribute('hidden')).toBeTrue();
    await (await dialog.getHarness(MatSelectHarness.with({ selector: '#action' })))
      .clickOptions({ text: 'enum.action.hold' });
    expect(document.querySelector('#current_value')?.closest('.field-container')?.hasAttribute('hidden')).toBeFalse();
  });

  it('shows the calculated purchase total in the table for legacy logs', () => {
    const { fixture } = createLogFixture([], [], {}, [{
      id: 1,
      date: '2026-12-04',
      action: 'buy',
      investment_id: 7,
      quantity: 3,
      price_per_unit: 10.25,
      fees: 1,
      invested_amount: null,
      currency: 'EUR',
    }]);
    const component = fixture.componentInstance;

    expect(component.columns().find(column => column.field === 'invested_amount'))
      .toEqual(jasmine.objectContaining({
        header: 'investments_log.trade_total',
        type: 'amount',
        footer: 'sum',
        decimals: 3,
      }));
    expect(component.investmentlogs()[0].invested_amount).toBe(31.75);
  });

  it('uses the localized title and updates the amount in the actual new movement dialog', async () => {
    const { root, http } = openLogDialog();
    const dialog = await root.getHarness(MatDialogHarness);
    expect(await dialog.getTitleText()).toBe('Nuevo movimiento de inversión');
    expect(await (await dialog.getHarness(MatInputHarness.with({ selector: '#fees' }))).getValue()).toBe('0');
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

  it('recalculates an existing sale with string-valued legacy amounts when fees change', async () => {
    const { fixture, http } = createLogFixture();
    fixture.componentInstance.openDialog(JSON.parse(
      '{"id":1,"action":"sell","quantity":"2","price_per_unit":"10","fees":"1","invested_amount":"19"}',
    ));
    const dialog = await TestbedHarnessEnvironment.documentRootLoader(fixture).getHarness(MatDialogHarness);
    const fees = await dialog.getHarness(MatInputHarness.with({ selector: '#fees' }));
    const amount = await dialog.getHarness(MatInputHarness.with({ selector: '#invested_amount' }));
    expect(await fees.getValue()).toBe('1');
    expect(await amount.getValue()).toBe('19');
    await fees.setValue('2');
    expect(await amount.getValue()).toBe('22');
    await fees.setValue('0');
    expect(await amount.getValue()).toBe('20');
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'common.save' }))).click();
    const request = http.expectOne({ method: 'PATCH', url: '/api/investment_logs/1' });
    expect(request.request.body).toEqual(jasmine.objectContaining({ invested_amount: 20, fees: '0' }));
    request.flush({ response: request.request.body });
    http.verify();
  });

  it('recalculates an existing manually entered total when fees change', async () => {
    const { fixture, http } = createLogFixture();
    fixture.componentInstance.openDialog(JSON.parse(
      '{"id":1,"action":"sell","quantity":"2","price_per_unit":"10","fees":"0","invested_amount":"25"}',
    ));
    const dialog = await TestbedHarnessEnvironment.documentRootLoader(fixture).getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#fees' }))).setValue('1');
    expect(await (await dialog.getHarness(MatInputHarness.with({ selector: '#invested_amount' }))).getValue()).toBe('21');
    http.verify();
  });

  it('derives unit price in the dialog from the total and units', async () => {
    const { root, http } = openLogDialog();
    const dialog = await root.getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatSelectHarness.with({ selector: '#action' }))).clickOptions({ text: 'enum.action.buy' });
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#invested_amount' }))).setValue('100');
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#quantity' }))).setValue('4');
    expect(await (await dialog.getHarness(MatInputHarness.with({ selector: '#price_per_unit' }))).getValue()).toBe('25');
    http.verify();
  });

  it('derives units in the dialog from the total and price', async () => {
    const { root, http } = openLogDialog();
    const dialog = await root.getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatSelectHarness.with({ selector: '#action' }))).clickOptions({ text: 'enum.action.buy' });
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#invested_amount' }))).setValue('100');
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#price_per_unit' }))).setValue('25');
    expect(await (await dialog.getHarness(MatInputHarness.with({ selector: '#quantity' }))).getValue()).toBe('4');
    http.verify();
  });

  it('submits a linked transfer with the units of both instruments', async () => {
    const { fixture, http } = createLogFixture(
      [{ id: 1, description: 'Portfolio' }],
      [{ id: 11, name: 'Source' }, { id: 12, name: 'Target' }],
      { '1': [
        { id: 21, investment_id: 1, instrument_id: 11, units: 10 },
        { id: 22, investment_id: 1, instrument_id: 12, units: 0 },
      ] },
    );
    fixture.componentInstance.openTransferDialog();
    const dialog = await TestbedHarnessEnvironment.documentRootLoader(fixture).getHarness(MatDialogHarness);
    await (await dialog.getHarness(MatSelectHarness.with({ selector: '#source_leg_id' }))).clickOptions({ text: 'Portfolio · Source' });
    await (await dialog.getHarness(MatSelectHarness.with({ selector: '#target_leg_id' }))).clickOptions({ text: 'Portfolio · Target' });
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#source_quantity' }))).setValue('4');
    await (await dialog.getHarness(MatInputHarness.with({ selector: '#target_quantity' }))).setValue('8');
    await (await dialog.getHarness(MatButtonHarness.with({ text: 'common.save' }))).click();
    const request = http.expectOne({ method: 'POST', url: '/api/investment_logs/transfer' });
    expect(request.request.body).toEqual(jasmine.objectContaining({
      source_leg_id: 21, target_leg_id: 22, source_quantity: '4', target_quantity: '8',
    }));
    request.flush({ response: [] });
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
