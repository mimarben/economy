/* eslint-disable */
/**
 * Investment: a position the user holds (one instrument in one account).
 *
 * Hand-written (no longer schema-generated). A position carries no money:
 * units and amounts are the sum of its movements (see Position model).
 */
import { CurrencyEnum } from "@app/core/const/Currency.enum";

export interface InvestmentBase {
  id?: number;
  description: string;
  /** Opening date (YYYY-MM-DD) */
  date?: string;
  currency: CurrencyEnum;
  instrument_id?: number | null;
  parent_investment_id?: number | null;
  isin?: string | null;
  account_id: number;
  category_id: number;
  net_contributed?: number;
  current_value?: number | null;
  total_pl?: number | null;
}
