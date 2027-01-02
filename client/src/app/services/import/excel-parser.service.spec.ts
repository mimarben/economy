/// <reference types="jasmine" />

import { CurrencyEnum } from '@app/core/const/Currency.enum';
import { ImportProfileBase as ImportProfile } from '@app/models/import/import-profileBase';
import { UtilsService } from '@utils/utils.service';
import { ImportTransaction } from '@app/models/import/import-transaction.model';
import { ExcelParserService } from './excel-parser.service';

describe('ExcelParserService', () => {
  let service: ExcelParserService;

  beforeEach(() => {
    service = new ExcelParserService(new UtilsService());
  });

  it('keeps completed PayPal purchases and discards lifecycle duplicates', () => {
    const profile = {
      id: 1,
      origin_id: 1,
      name: 'PayPal CSV',
      header_row_guess: 1,
      columns: {
        date: ['fecha'],
        description: ['nombre'],
        description_fallback: ['tipo'],
        amount: ['total'],
        balance: ['saldo'],
        currency: ['divisa'],
        status: ['estado'],
        transaction_type: ['tipo'],
        allowed_statuses: ['completado'],
        discard_types: [
          'autorizacion general',
          'deposito bancario en cuenta paypal',
        ],
      },
      created_at: '2026-01-01',
      updated_at: '2026-01-01',
    } satisfies ImportProfile;
    const rows = [
      ['Fecha', 'Nombre', 'Tipo', 'Estado', 'Divisa', 'Total', 'Saldo'],
      ['02/01/2026', 'OpenAI', 'Pago con Pago exprés', 'Completado', 'USD', '-9,99', '-9,99'],
      ['02/01/2026', 'OpenAI', 'Autorización general', 'Completado', 'USD', '-9,99', '0,00'],
      ['02/01/2026', '', 'Depósito bancario en cuenta PayPal', 'Pendiente', 'USD', '9,99', '0,00'],
    ];

    const result = service.parse(rows, profile);

    expect(result?.transactions.length).toBe(3);
    expect(result?.transactions[0]).toEqual(jasmine.objectContaining({
      date: '2026-01-02',
      description: 'OpenAI',
      amount: -9.99,
      currency: CurrencyEnum.USD,
      ignore_in_analysis: false,
      selected: true,
    }));
    expect(result?.transactions[1].ignore_in_analysis).toBeTrue();
    expect(result?.transactions[1].selected).toBeFalse();
    expect(result?.transactions[2].description)
      .toBe('Depósito bancario en cuenta PayPal');
    expect(result?.transactions[2].ignore_in_analysis).toBeTrue();
  });

  it('shows negative ING PayPal charges as discarded without dropping them', () => {
    const profile = {
      id: 2,
      origin_id: 2,
      name: 'ING Excel Account',
      header_row_guess: 1,
      columns: {
        date: ['fecha'],
        description: ['descripcion'],
        amount: ['importe'],
        discard_negative_descriptions: ['paypal'],
      },
      created_at: '2026-01-01',
      updated_at: '2026-01-01',
    } satisfies ImportProfile;
    const rows = [
      ['Fecha', 'Descripción', 'Importe'],
      ['02/01/2026', 'PAYPAL * OPENAI', '-9,99'],
    ];

    const result = service.parse(rows, profile);

    expect(result?.transactions[0].ignore_in_analysis).toBeTrue();
    expect(result?.transactions[0].selected).toBeFalse();
  });

  it('automatically discards the exact Carrefour financing receipt, but not Carrefour purchases', () => {
    const profile = {
      id: 4,
      origin_id: 4,
      name: 'Bank statement',
      header_row_guess: 1,
      columns: {
        date: ['fecha'],
        description: ['concepto'],
        amount: ['importe'],
      },
      created_at: '2026-01-01',
      updated_at: '2026-01-01',
    } satisfies ImportProfile;
    const rows = [
      ['Fecha', 'Concepto', 'Importe'],
      ['02/01/2026', 'Recibo FINANCIERA CARREFOUR S.A. 1234', '-120,00'],
      ['02/01/2026', 'Compra FINANCIERA CARREFOUR S.A.', '-40,00'],
      ['02/01/2026', 'CARREFOUR MARKET', '-20,00'],
      ['02/01/2026', 'Recibo FINANCIERA CARREFOUR S.A.', '120,00'],
      ['02/01/2026', 'Recibo FINANCIERA CARREFOUR S.A. sin importe', ''],
      ['02/01/2026', 'Recibo FINANCIERA CARREFOUR S.A.U.', '-30,00'],
    ];

    const result = service.parse(rows, profile);

    expect(result?.transactions).toHaveSize(6);
    expect(result?.transactions.map(transaction => transaction.ignore_in_analysis)).toEqual([
      true,
      false,
      false,
      true,
      true,
      false,
    ]);
    expect(result?.transactions[0].selected).toBeFalse();
  });

  it('parses MyInvestor dates and amounts using the CSV profile', () => {
    const profile = {
      id: 3,
      origin_id: 3,
      name: 'MyInvestor Cuenta Remunerada CSV',
      header_row_guess: 1,
      columns: {
        date: ['fecha de operación'],
        date_format: ['M/d/yyyy'],
        description: ['concepto'],
        amount: ['importe'],
        currency: ['divisa'],
        reconcile_balance: ['false'],
      },
      created_at: '2026-01-01',
      updated_at: '2026-01-01',
    } satisfies ImportProfile;
    const rows = [
      ['Fecha de operación', 'Fecha de valor', 'Concepto', 'Importe', 'Divisa'],
      ['12/10/2026', '12/10/2026', 'Aportacion a mi cartera', '-77', 'EUR'],
      ['12/10/2026', '12/7/2026', 'MYINVESTOR CARTERA PERMANENTE', '-125', 'EUR'],
      ['12/10/2026', '12/9/2026', 'PERIODO 09/11/2026 09/12/2026', '1,45', 'EUR'],
      ['12/5/2026', '12/5/2026', 'Aportacion automatica cartera', '-335', 'EUR'],
      ['12/3/2026', '12/3/2026', 'Ahorro jubilacion', '460', 'EUR'],
      ['11/24/2026', '11/24/2026', 'AXA TRESOR COURT TERME C ACC E', '-9,97', 'EUR'],
    ];

    const result = service.parse(rows, profile);

    expect(result?.transactions.map(transaction => transaction.date)).toEqual([
      '2026-12-10',
      '2026-12-10',
      '2026-12-10',
      '2026-12-05',
      '2026-12-03',
      '2026-11-24',
    ]);
    expect(result?.transactions.map(transaction => transaction.amount)).toEqual([
      -77,
      -125,
      1.45,
      -335,
      460,
      -9.97,
    ]);
    expect(result?.transactions.every(transaction => transaction.currency === CurrencyEnum.EUR)).toBeTrue();
  });

  it('does not report mismatches for newest-first statements in chronological order', () => {
    const transactions: ImportTransaction[] = [
      { date: '2026-01-03', description: 'Newest', amount: -10, balance: 80, selected: true },
      { date: '2026-01-02', description: 'Middle', amount: -20, balance: 90, selected: true },
      { date: '2026-01-01', description: 'Oldest', amount: 110, balance: 110, selected: true },
    ];

    expect(service.validateBalanceChain(transactions)).toBe(0);
    expect(transactions.some(transaction => transaction.balanceMismatch)).toBeFalse();
  });

  it('reports a real balance mismatch', () => {
    const transactions: ImportTransaction[] = [
      { date: '2026-01-02', description: 'Newest', amount: -10, balance: 85, selected: true },
      { date: '2026-01-01', description: 'Oldest', amount: -10, balance: 100, selected: true },
    ];

    expect(service.validateBalanceChain(transactions)).toBe(1);
    expect(transactions[0].balanceMismatch).toBeTrue();
  });

  it('does not validate or retain balance mismatches for discarded rows', () => {
    const discarded: ImportTransaction = {
      date: 'invalid date',
      description: 'Discarded',
      amount: Number.NaN,
      balance: 100,
      selected: false,
      ignore_in_analysis: true,
      balanceMismatch: true,
    };

    expect(service.validateBalanceChain([discarded])).toBe(0);
    expect(discarded.balanceMismatch).toBeFalse();
  });

  it('disables statement reconciliation for external wallet profiles', () => {
    const paypalProfile = {
      id: 10,
      origin_id: 10,
      name: 'PayPal CSV',
      header_row_guess: 1,
      columns: {
        date: ['fecha'],
        description: ['nombre'],
        amount: ['total'],
        reconcile_balance: ['false'],
      },
      created_at: '2026-01-01',
      updated_at: '2026-01-01',
    } satisfies ImportProfile;

    expect(service.shouldReconcileBalance(paypalProfile)).toBeFalse();
  });
});
