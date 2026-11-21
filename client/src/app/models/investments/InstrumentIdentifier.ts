/* eslint-disable */
/**
 * InstrumentIdentifier: ISIN/ticker/símbolo de un instrumento.
 * Así se asignan los ISIN a los fondos de una cartera.
 */

export type IdentifierType = 'ISIN' | 'TICKER' | 'SYMBOL' | 'PROVIDER' | 'INTERNAL';

export interface InstrumentIdentifier {
  id?: number;
  instrument_id: number;
  identifier_type: IdentifierType | string;
  value: string;
  exchange?: string | null;
  provider?: string | null;
  is_primary?: boolean;
  created_at?: string;
  updated_at?: string;
}
