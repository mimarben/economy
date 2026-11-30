/**
 * Formatting helpers for positions, movements and quotes.
 * Intl is driven by the UI language so numbers never depend on which
 * Angular locales happen to be registered.
 */

const CRYPTO_CURRENCIES = new Set([
  'BTC', 'ETH', 'USDC', 'DOGE', 'LTC', 'XRP', 'XLM', 'ADA', 'DOT', 'SOL', 'SHIB', 'TRX',
]);

/** Markets that can be attached to a ticker (same codes as the backend). */
export const EXCHANGES: { code: string; label: string }[] = [
  { code: 'XETR', label: 'Xetra (DE)' },
  { code: 'XFRA', label: 'Frankfurt (F)' },
  { code: 'XLON', label: 'LSE (L)' },
  { code: 'XMAD', label: 'BME (MC)' },
  { code: 'XMIL', label: 'Borsa Italiana (MI)' },
  { code: 'XPAR', label: 'Euronext París (PA)' },
  { code: 'XAMS', label: 'Euronext Ámsterdam (AS)' },
  { code: 'XSWX', label: 'SIX Suiza (SW)' },
  { code: 'XSTO', label: 'Estocolmo (ST)' },
  { code: 'XNAS', label: 'NASDAQ' },
  { code: 'XNYS', label: 'NYSE' },
  { code: 'XTSE', label: 'Toronto (TO)' },
  { code: 'XASX', label: 'Australia (AX)' },
];

export function localeOf(language: string | null | undefined): string {
  const base = (language ?? 'es').split('-')[0];
  return base === 'en' ? 'en-GB' : 'es-ES';
}

export function formatNumber(
  value: number | null | undefined,
  language: string | null | undefined,
  decimals = 2,
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  return new Intl.NumberFormat(localeOf(language), {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
}

export function formatMoney(
  value: number | null | undefined,
  currency: string | null | undefined,
  language: string | null | undefined,
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  const code = currency || 'EUR';
  if (CRYPTO_CURRENCIES.has(code)) {
    return `${formatNumber(value, language, 8)} ${code}`;
  }
  try {
    return new Intl.NumberFormat(localeOf(language), {
      style: 'currency',
      currency: code,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return `${formatNumber(value, language)} ${code}`;
  }
}

/** Money with an explicit + / - sign (for gains and losses). */
export function formatSignedMoney(
  value: number | null | undefined,
  currency: string | null | undefined,
  language: string | null | undefined,
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  const text = formatMoney(Math.abs(value), currency, language);
  if (value < 0) {
    return `-${text}`;
  }
  return value > 0 ? `+${text}` : text;
}

export function formatPercent(
  value: number | null | undefined,
  language: string | null | undefined,
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  const text = formatNumber(Math.abs(value), language);
  if (value < 0) {
    return `-${text}%`;
  }
  return value > 0 ? `+${text}%` : `${text}%`;
}

/** Units held: up to 8 decimals for crypto, plain for everything else. */
export function formatUnits(
  value: number | null | undefined,
  currency: string | null | undefined,
  language: string | null | undefined,
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  if (CRYPTO_CURRENCIES.has(currency || '')) {
    return value.toFixed(8).replace(/0+$/, '').replace(/\.$/, '');
  }
  const trimmed = Number(value.toFixed(6));
  return new Intl.NumberFormat(localeOf(language), { maximumFractionDigits: 6 }).format(trimmed);
}

/** Price per unit: 2 decimals for fiat, more for cheap or crypto assets. */
export function formatPrice(
  value: number | null | undefined,
  currency: string | null | undefined,
  language: string | null | undefined,
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  if (CRYPTO_CURRENCIES.has(currency || '')) {
    return formatUnits(value, currency, language);
  }
  return formatNumber(value, language, Math.abs(value) < 10 ? 4 : 2);
}

/** Today's date as YYYY-MM-DD (what the API expects). */
export function todayIso(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}

/** Number from an input (null when empty). */
export function numberOf(value: unknown): number | null {
  if (value === null || value === undefined || value === '') {
    return null;
  }
  const parsed = Number(value);
  return Number.isNaN(parsed) ? null : parsed;
}
