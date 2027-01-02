/* eslint-disable */
/**
 * Models for market quotes and the investments dashboard.
 * Hand-written (not schema-generated): these endpoints return computed
 * payloads (joins of contributions + cached quotes), not CRUD entities.
 */

/** Quote status: ok = fresh, stale = cached older than TTL, unavailable = no data. */
export type QuoteStatus = 'ok' | 'stale' | 'unavailable';

/** Asset class / categoría del instrumento */
export type AssetClass = 'ETF' | 'FUND' | 'STOCK' | 'CRYPTO' | 'BOND' | 'MANAGED_PORTFOLIO' | 'OTHER';

/** Estado de la posición: ACTIVE o CLOSED */
export type PositionStatus = 'ACTIVE' | 'CLOSED';

/**
 * Componente de un instrumento (p.ej. un fondo dentro de una cartera gestionada).
 * Exposición analítica: nunca suma al valor del padre.
 */
export interface CompositionItem {
  instrument_id: number;
  name: string;
  isin?: string | null;
  asset_class?: AssetClass | string | null;
  currency?: string | null;
  weight?: number | null;
  quantity?: number | null;
  note?: string | null;
  last_price?: number | null;
  change_pct?: number | null;
  quote_status?: QuoteStatus;
  fetched_at?: string | null;
}

/** Tipo de precio para frescura de cotización */
export type PriceType = 'EOD' | 'DELAYED' | 'REAL_TIME' | 'NAV';

export interface MarketDailyClose {
  day: string;
  price: number;
  currency: string;
}

export interface MarketHistoryPoint {
  instrument_id: number;
  price: number;
  currency?: string | null;
  quoted_at: string;
  price_type?: PriceType | null;
  source?: string | null;
}

export interface MarketQuote {
  isin?: string | null;
  symbol?: string | null;
  name?: string | null;
  instrument_type?: string | null;
  currency?: string | null;
  last_price?: number | null;
  previous_close?: number | null;
  change_abs?: number | null;
  change_pct?: number | null;
  source?: string | null;
  fetched_at?: string | null;
  /** When the market quote was actually valid (EOD/NAV time). */
  quoted_at?: string | null;
  /** EOD | DELAYED | REAL_TIME | NAV */
  price_type?: string | null;
  status: QuoteStatus;
}

export interface DashboardEntry extends Omit<MarketQuote, 'status'> {
  investment_id: number;
  isin?: string | null;
  name: string;
  category_id?: number | null;
  category_name?: string | null;
  asset_class?: AssetClass | null;
  instrument_id?: number | null;
  /** Exposición subyacente (solo análisis, nunca suma valor). */
  composition?: CompositionItem[];
  total_invested: number;
  total_contributed?: number;
  current_value?: number | null;
  valuation_source?: 'manual' | 'market' | 'none';
  contributions: number;
  last_contribution_date?: string | null;
  /** Units held from the latest investment log; null = never logged. */
  units?: number | null;
  /** True when some contributions of this ISIN have no log. */
  units_partial?: boolean;
  /** Last hand-recorded valuation (sum of latest log current_value). */
  reported_value?: number | null;
  /** units x last_price, when both are known. */
  market_value?: number | null;
  /** market_value - total_contributed. */
  unrealized_pl?: number | null;
  unrealized_pl_pct?: number | null;
  interest?: number;
  quote_status: QuoteStatus;
  position_status?: PositionStatus;
  last_log_date?: string | null;
  /** When the market quote was actually valid (EOD/NAV time). */
  quoted_at?: string | null;
  /** EOD | DELAYED | REAL_TIME | NAV */
  price_type?: PriceType | null;
  /** Backward-compat alias for source */
  last_quote_source?: string | null;
  has_composition?: boolean;
}

/** Inversión sin ISIN (cartera gestionada, cripto, efectivo): valorada a mano. */
export interface UnquotedEntry {
  investment_id: number;
  name: string;
  currency?: string | null;
  total_contributed: number;
  last_contribution_date?: string | null;
  /** Units held from the latest investment log; null = never logged. */
  units?: number | null;
  /** Last hand-recorded valuation. */
  reported_value?: number | null;
  /** reported_value (manual valuation). */
  value?: number | null;
  /** reported_value - total_contributed. */
  unrealized_pl?: number | null;
  unrealized_pl_pct?: number | null;
  last_log_date?: string | null;
  /** Instrumento enlazado y su exposición subyacente, si existe. */
  instrument_id?: number | null;
  composition?: CompositionItem[];
}

export interface InvestmentsDashboard {
  entries: DashboardEntry[];
  /** Investments without ISIN, valued manually (managed portfolios, crypto). */
  unquoted_entries?: UnquotedEntry[];
  without_isin_count?: number;
  without_isin_amount?: number;
  total_contributed: number;
  total_invested: number;
  /** Sums over entries that have a value; null when none do. */
  total_market_value?: number | null;
  total_unrealized_pl?: number | null;
  /** Sum of hand-recorded values of unquoted entries; null when none. */
  total_reported_value?: number | null;
  /** Sum of unrealized_pl of unquoted entries (manual valuation). */
  total_reported_pl?: number | null;
  totals_by_currency?: Record<string, {
    total_invested: number;
    current_value: number;
    unrealized_pl: number;
    valued_count: number;
  }>;
  generated_at: string;
}

/**
 * Investment history types: parent value/contributed series + child instrument series.
 */

export interface InvestmentHistoryPoint {
  date: string;
  value?: number | null;
  contributed: number;
  contributed_value?: number | null;
  source: 'manual' | 'market' | 'log';
}

export interface InvestmentChildHistory {
  instrument_id: number;
  name: string;
  isin?: string | null;
  asset_class?: string | null;
  weight: number;
  points: MarketHistoryPoint[];
}

export interface InvestmentHistoryResponse {
  investment_id: number;
  name: string;
  currency?: string | null;
  parent_points: InvestmentHistoryPoint[];
  children: InvestmentChildHistory[];
}

/**
 * Resultado de búsqueda universal de instrumentos
 */
export interface InstrumentSearchResult {
  isin?: string | null;
  symbol?: string | null;
  name: string;
  asset_class?: AssetClass | null;
  category?: string | null;
  currency?: string | null;
  exchange?: string | null;
  provider?: string | null;
  description?: string | null;
}

/**
 * Petición de búsqueda universal
 */
export interface SearchRequest {
  query: string;
  limit?: number;
}

/**
 * Respuesta de búsqueda universal
 */
export interface SearchResponse {
  results: InstrumentSearchResult[];
  total: number;
}
