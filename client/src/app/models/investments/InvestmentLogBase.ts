/* eslint-disable */
/**
 * InvestmentLog: one movement or valuation of a position.
 *
 * Per action the user enters:
 * - buy / sell: quantity, price_per_unit, optional fees
 *   → invested_amount = quantity × price_per_unit + fees (auto-calculated)
 *   When the bank charges a different total, set invested_amount directly.
 * - transfer: quantity (positive = in, negative = out), optional price_per_unit
 * - dividend / fee: invested_amount (no units)
 * - hold: current_value (bank valuation), optional quantity and price_per_unit
 *
 * invested_amount is the entered or calculated trade total. A calculated sale
 * total is not necessarily the net proceeds.
 * current_value is ONLY for the 'hold' action (bank statement valuation).
 */
import { MovementAction } from '@investments_models/Position';

export interface InvestmentLogBase {
  id?: number;
  date: string;
  action: MovementAction;
  investment_id: number;
  source_account_id?: number | null;
  investment_instrument_id?: number | null;
  quantity?: number | null;
  price_per_unit?: number | null;
  fees?: number | null;
  /** Trade total; auto-calculated with fees added when omitted */
  invested_amount?: number | null;
  /** Bank valuation — ONLY for the 'hold' action */
  current_value?: number | null;
  note?: string | null;
  origin?: string | null;
  currency?: string | null;
  external_ref?: string | null;
}
