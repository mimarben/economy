import { FormGroup } from '@angular/forms';
import { InvestmentLogBase } from '@investments_models/InvestmentLogBase';
import { FormFieldConfig } from '@shared/generic-form/form-config';

const TRADE_FIELDS = ['quantity', 'price_per_unit', 'invested_amount'] as const;
type TradeField = typeof TRADE_FIELDS[number];
type TradeAction = 'buy' | 'sell';
type TradeValues = Partial<Record<TradeField | 'fees', unknown>>;

const UNIT_SCALE = 100_000_000;
const GROSS_UNITS = 10n ** 16n; // quantity and price have 8 decimals each
const FEE_TO_GROSS = 1_000_000n;
// A trade total is units x fund NAV, so it keeps three decimals instead of cents.
const TRADE_DECIMALS = 3;
// The bank statement valuation is a plain money amount.
const VALUATION_DECIMALS = 2;

/** Gross units per one unit of money written with `decimals` decimals. */
function grossUnitsPerMoney(decimals: number): bigint {
  return GROSS_UNITS / 10n ** BigInt(decimals);
}

const decimalFormat = new Intl.NumberFormat('en-US', { useGrouping: false, maximumFractionDigits: 20 });

function isTrade(action: unknown): action is TradeAction {
  return action === 'buy' || action === 'sell';
}

function isEmpty(value: unknown): boolean {
  return value == null || value === '';
}

function scaled(value: unknown, digits: number, allowZero = false): bigint | null {
  if (isEmpty(value) || (typeof value !== 'number' && typeof value !== 'string')) return null;
  const number = Number(value);
  if (!Number.isFinite(number) || number < 0) return null;
  const [whole, fraction = ''] = decimalFormat.format(number).split('.');
  const units = BigInt(whole + fraction.padEnd(digits, '0').slice(0, digits));
  const rounded = units + (Number(fraction[digits] ?? '0') >= 5 ? 1n : 0n);
  return rounded > 0n || allowZero ? rounded : null;
}

function calculate(
  field: TradeField,
  values: TradeValues,
  legacySale = false,
  decimals = TRADE_DECIMALS,
): number | null {
  const money = 10 ** decimals;
  const perMoney = grossUnitsPerMoney(decimals);
  const fees = scaled(isEmpty(values.fees) ? 0 : values.fees, 10, true);
  if (fees === null) return null;
  // Quantities and prices have 8 decimals each, so their product has 16.
  const fee = fees * FEE_TO_GROSS * (legacySale ? -1n : 1n);
  const quantity = scaled(values.quantity, 8);
  const price = scaled(values.price_per_unit, 8);
  const total = scaled(values.invested_amount, decimals);
  const divisor = field === 'invested_amount' ? perMoney : field === 'quantity' ? price : quantity;
  const gross = field === 'invested_amount'
    ? quantity !== null && price !== null ? quantity * price + fee : null
    : total === null ? null : total * perMoney - fee;
  if (divisor === null || gross === null || gross <= 0n) return null;
  const rounded = (2n * gross + divisor) / (2n * divisor);
  return rounded > 0n ? Number(rounded) / (field === 'invested_amount' ? money : UNIT_SCALE) : null;
}

export function calculateTradeTotal(
  quantity: unknown,
  pricePerUnit: unknown,
  fees: unknown = 0,
): number | null {
  return calculate('invested_amount', {
    quantity,
    price_per_unit: pricePerUnit,
    fees,
  });
}

export function calculateValuationTotal(
  quantity: unknown,
  nav: unknown,
): number | null {
  return calculate('invested_amount', {
    quantity,
    price_per_unit: nav,
    fees: 0,
  }, false, VALUATION_DECIMALS);
}

export function withValuationCalculation(
  fields: FormFieldConfig[],
): FormFieldConfig[] {
  let valueWasDerived = false;

  return fields.map(field => {
    if (!['action', 'quantity', 'price_per_unit', 'current_value'].includes(field.key)) {
      return field;
    }
    return {
      ...field,
      onChange: (value: unknown, form: FormGroup) => {
        field.onChange?.(value, form);
        const action = form.get('action')?.value;
        if (action !== 'hold') {
          if (valueWasDerived) {
            form.get('current_value')?.setValue(null, { emitEvent: false });
          }
          valueWasDerived = false;
          return;
        }
        if (field.key === 'current_value' && !isEmpty(value)) {
          valueWasDerived = false;
          return;
        }
        const total = calculateValuationTotal(
          form.get('quantity')?.value,
          form.get('price_per_unit')?.value,
        );
        if (total != null) {
          valueWasDerived = true;
          form.get('current_value')?.setValue(total, { emitEvent: false });
        }
      },
    };
  });
}

export function withTradeCalculation(
  fields: FormFieldConfig[],
  initial?: Partial<InvestmentLogBase>,
): FormFieldConfig[] {
  const initialTotal = scaled(initial?.invested_amount, TRADE_DECIMALS);
  const calculatedTotal = initial && calculate('invested_amount', initial);
  const legacyTotal = initial?.action === 'sell' && calculate('invested_amount', initial, true);
  // A stored total comes from the calculation when it matches what the formula
  // gives now (three decimals) or the cent rounding used before.
  const matchesCalculated = (total: number | false | null | undefined) => initialTotal !== null
    && (initialTotal === scaled(total, TRADE_DECIMALS) || initialTotal === scaled(total, 2));
  let derived: TradeField | undefined = initial && isTrade(initial.action)
    && (matchesCalculated(calculatedTotal) || matchesCalculated(legacyTotal))
      ? 'invested_amount'
      : undefined;

  return fields.map(field => {
    const tradeField = TRADE_FIELDS.find(key => key === field.key);
    if (!tradeField && field.key !== 'fees' && field.key !== 'action') return field;
    return {
      ...field,
      onChange: (value: unknown, form: FormGroup) => {
        field.onChange?.(value, form);
        if (value === '' && (tradeField || field.key === 'fees')) {
          form.get(field.key)?.setValue(null, { emitEvent: false });
        }
        const action: unknown = form.get('action')?.value;
        if (!isTrade(action)) {
          if (derived) form.get(derived)?.setValue(null, { emitEvent: false });
          derived = undefined;
          return;
        }
        if (tradeField && tradeField === derived) derived = undefined;
        if (tradeField && isEmpty(value)) {
          if (derived) form.get(derived)?.setValue(null, { emitEvent: false });
          derived = undefined;
          return;
        }
        const values: TradeValues = {
          quantity: form.get('quantity')?.value,
          price_per_unit: form.get('price_per_unit')?.value,
          invested_amount: form.get('invested_amount')?.value,
          fees: form.get('fees')?.value,
        };
        if ((tradeField === 'quantity' || tradeField === 'price_per_unit')
            && (derived == null || derived === 'invested_amount')
            && !isEmpty(values.quantity) && !isEmpty(values.price_per_unit)) {
          derived = 'invested_amount';
          form.get('invested_amount')?.setValue(calculate('invested_amount', values), { emitEvent: false });
          return;
        }
        const missing = TRADE_FIELDS.filter(key => isEmpty(values[key]));
        derived ??= missing.length === 1 ? missing[0] : undefined;
        if (!derived && field.key === 'fees' && !isEmpty(values.quantity) && !isEmpty(values.price_per_unit)) {
          derived = 'invested_amount';
        }
        if (derived) form.get(derived)?.setValue(calculate(derived, values), { emitEvent: false });
      },
    };
  });
}
