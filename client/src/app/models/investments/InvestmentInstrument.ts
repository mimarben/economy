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
  created_at?: string;
  updated_at?: string;
}