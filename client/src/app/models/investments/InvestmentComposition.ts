/**
 * Current or historical composition of a catalog instrument (what a
 * cartera or fund-of-funds is made of). It belongs to the instrument, never
 * to a position: the same portfolio can be held in several accounts.
 */
export interface InvestmentComposition {
  id?: number;
  instrument_id: number;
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
  instrument_id: number;
  total_weight: number;
  is_complete: boolean;
  components: number;
}
