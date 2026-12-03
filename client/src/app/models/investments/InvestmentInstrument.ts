/* eslint-disable */
export interface InvestmentInstrument {
  id?: number;
  investment_id: number;
  instrument_id?: number | null;
  isin?: string | null;
  ticker?: string | null;
  market?: string | null;
  units: number;
  price_per_unit?: number | null;
  total?: number | null;
  percentage?: number | null;
  market_price?: number | null;
  market_total?: number | null;
  market_percentage?: number | null;
  created_at?: string;
  updated_at?: string;
}