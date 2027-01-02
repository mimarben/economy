/* eslint-disable */
/**
 * Models for positions: an investment (one instrument in one account) with
 * everything its movements add up to. Hand-written: these endpoints return
 * computed payloads, not CRUD entities.
 */

/** hold is a bank valuation snapshot; deposit is a cash contribution. */
export type MovementAction = 'buy' | 'sell' | 'deposit' | 'transfer' | 'dividend' | 'interest' | 'fee' | 'hold';

/** market = units x quote, bank = latest valuation recorded from the bank, none */
export type ValuationSource = 'market' | 'bank' | 'cost' | 'none';

/** ok = fresh, stale = cached, unavailable = no data, currency_mismatch = quote in another currency */
export type QuoteStatus = 'ok' | 'stale' | 'unavailable' | 'currency_mismatch';

export type PositionStatus = 'ACTIVE' | 'CLOSED';

export interface Movement {
  id: number;
  date: string;
  action: MovementAction;
  quantity?: number | null;
  price_per_unit?: number | null;
  fees?: number | null;
  currency?: string | null;
  /** Charged (buy/sell) or moved amount */
  amount?: number | null;
  /** Bank valuation, only for 'hold' */
  current_value?: number | null;
  note?: string | null;
  origin?: string | null;
  investment_instrument_id?: number | null;
  units_after?: number | null;
  avg_price_after?: number | null;
}

/** One component of the position's instrument (carteras, fund-of-funds). */
export interface CompositionPart {
  instrument_id: number;
  name: string;
  isin?: string | null;
  asset_class?: string | null;
  currency?: string | null;
  weight: number;
  note?: string | null;
  units?: number | null;
  avg_price?: number | null;
  estimated_value?: number | null;
  estimated_market_value?: number | null;
  gain_abs?: number | null;
  gain_pct?: number | null;
  last_price?: number | null;
  quote_currency?: string | null;
  quoted_at?: string | null;
  quote_status: QuoteStatus;
}

export interface Position {
  investment_id: number;
  name: string;
  open_date: string;
  account_id: number;
  account_name?: string | null;
  category_id: number;
  category_name?: string | null;
  currency?: string | null;
  position_status: PositionStatus;
  parent_investment_id?: number | null;
  has_members?: boolean;

  instrument_id?: number | null;
  instrument_name?: string | null;
  isin?: string | null;
  ticker?: string | null;
  exchange?: string | null;
  asset_class?: string | null;

  units?: number | null;
  avg_price?: number | null;
  cash_in: number;
  cash_out: number;
  net_contributed: number;
  dividends: number;
  interest: number;
  fees: number;
  realized_pl: number;
  movement_count: number;
  buy_count: number;
  first_movement_date?: string | null;
  last_movement_date?: string | null;
  last_buy_date?: string | null;
  incomplete_count: number;

  value?: number | null;
  valuation_source: ValuationSource;
  market_value?: number | null;
  cost_value?: number | null;
  unrealized_pl?: number | null;
  total_pl?: number | null;
  pl_pct?: number | null;

  bank_value?: number | null;
  bank_units?: number | null;
  bank_price?: number | null;
  bank_date?: string | null;
  estimated_market_value?: number | null;
  estimated_market_date?: string | null;

  last_price?: number | null;
  quote_currency?: string | null;
  quote_symbol?: string | null;
  previous_close?: number | null;
  change_abs?: number | null;
  change_pct?: number | null;
  quote_source?: string | null;
  fetched_at?: string | null;
  quoted_at?: string | null;
  price_type?: string | null;
  quote_status: QuoteStatus;

  has_composition: boolean;
  composition: CompositionPart[];
  managed_portfolio?: ManagedPortfolio | null;
}

export interface FundTradeInput {
  isin: string;
  date: string;
  action: 'buy' | 'sell';
  quantity: string;
  price_per_unit: string;
  fees: string;
  amount?: string | null;
}

export interface FundTrade extends Omit<FundTradeInput, 'quantity' | 'price_per_unit' | 'fees' | 'amount'> {
  id: number;
  quantity: number;
  price_per_unit: number;
  fees: number;
  amount: number | null;
  exact?: Pick<FundTradeInput, 'quantity' | 'price_per_unit' | 'fees' | 'amount'>;
}

export interface TrackedFund {
  instrument_id: number;
  isin: string;
  name: string;
  opening_quantity: string;
  opening_nav: string | null;
  opening_value: string;
  reported_cost: string | null;
  quantity: string;
  average_price: string | null;
  purchase_average: string | null;
  comparable_average: string | null;
  comparable_gain: string | null;
  comparable_gain_pct?: number | null;
  nav: string | null;
  nav_date: string | null;
  value: string | null;
  weight_pct?: number | null;
  gain: string | null;
  realized_gain: string;
  trades: FundTrade[];
}

export interface ManagedPortfolio {
  date: string;
  opening_nav_date: string;
  opening_funds_value: string;
  opening_cash: string | null;
  cash_change: string;
  cash: string | null;
  contributions: string;
  withdrawals: string;
  valuation_date: string | null;
  funds_value: string | null;
  value: string | null;
  gain: string | null;
  realized_gain: string;
  funds: TrackedFund[];
}

export interface PositionTotals {
  currency: string;
  positions: number;
  /** Positions with units but no valuation */
  unvalued: number;
  cash_in: number;
  cash_out: number;
  net_contributed: number;
  value?: number | null;
  market_value?: number | null;
  bank_value?: number | null;
  cost_value?: number | null;
  dividends: number;
  interest: number;
  fees: number;
  realized_pl: number;
  unrealized_pl?: number | null;
  total_pl?: number | null;
  pl_pct?: number | null;
}

export interface PositionList {
  positions: Position[];
  totals: PositionTotals[];
  generated_at: string;
}

export interface PositionDetail extends Position {
  movements: Movement[];
}
