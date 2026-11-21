/**
 * Current or historical composition of a user's investment position.
 */
export interface InvestmentComposition {
  id?: number;
  parent_investment_id: number;
  component_instrument_id: number;
  weight: number;
  valid_from: string;
  valid_to?: string | null;
  note?: string | null;
  source?: string | null;
}

export interface CompositionComponentInput {
  component_instrument_id: number;
  weight: number;
  note?: string | null;
}

export interface CompositionUpsert {
  items: CompositionComponentInput[];
  valid_from: string;
  allow_incomplete: boolean;
}

export interface CompositionSummary {
  parent_investment_id: number;
  total_weight: number;
  is_complete: boolean;
  components: number;
}

// Backward-compatible exported name for existing imports.
export type InstrumentComposition = InvestmentComposition;
