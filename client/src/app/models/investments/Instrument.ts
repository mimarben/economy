/* eslint-disable */
/**
 * Instrument: fondo, ETF, acción, cartera gestionada... del catálogo local.
 * Vinculado a investments vía instrument_id y a sus ISINs vía identificadores.
 */

export type AssetClass = 'ETF' | 'FUND' | 'STOCK' | 'CRYPTO' | 'BOND' | 'MANAGED_PORTFOLIO' | 'OTHER';

export interface Instrument {
  id?: number;
  name: string;
  description?: string | null;
  issuer?: string | null;
  asset_class: AssetClass | string;
  category_id?: number | null;
  instrument_type?: string | null;
  currency: string;
  is_active?: boolean;
  created_at?: string;
  updated_at?: string;
  identifiers?: InstrumentIdentifier[];
}

export interface InstrumentIdentifier {
  id?: number;
  instrument_id?: number;
  identifier_type: string;
  value: string;
  exchange?: string | null;
  provider?: string | null;
  is_primary?: boolean;
}

/** Instrumento con datos para selects: "id — nombre" */
export interface InstrumentOption {
  value: number;
  label: string;
}

export function toInstrumentOption(i: Instrument): InstrumentOption {
  return { value: i.id as number, label: `${i.name} (${i.asset_class})` };
}
