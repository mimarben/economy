/* eslint-disable */
/**
 * Instrument: fondo, ETF, acción, cartera gestionada... del catálogo local.
 * Las posiciones (investments) lo referencian por instrument_id.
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
  /** ISIN del producto (único entre instrumentos activos); null si no tiene */
  isin?: string | null;
  /** Ticker de la línea que muestra el bróker (8PSG, SAP...). */
  ticker?: string | null;
  /** Mercado de esa línea, código MIC (XETR, XNAS, XLON...). */
  exchange?: string | null;
  /** Divisa de esa línea (EUR, USD...). */
  quote_currency?: string | null;
  is_active?: boolean;
  created_at?: string;
  updated_at?: string;
}

/** Instrumento con datos para selects: "id — nombre" */
export interface InstrumentOption {
  value: number;
  label: string;
}

export function toInstrumentOption(i: Instrument): InstrumentOption {
  return { value: i.id as number, label: `${i.name} (${i.asset_class})` };
}
