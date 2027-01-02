export function isDividendCategoryName(name: string | null | undefined): boolean {
  const normalized = String(name ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .trim()
    .toLowerCase();

  return [
    'dividendo',
    'dividendos',
    'dividend',
    'dividends',
    'dividendos (inversion)',
    'dividends (investment)',
  ].includes(normalized);
}

export function isTransferCategoryName(name: string | null | undefined): boolean {
  const normalized = String(name ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .trim()
    .toLowerCase();

  return ['traspaso', 'traspasos', 'transfer', 'transfers'].includes(normalized);
}
