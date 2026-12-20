const collatorEs = new Intl.Collator('es', {
  sensitivity: 'base',
  numeric: true,
});

export function compararEs(first: unknown, second: unknown): number {
  return collatorEs.compare(String(first ?? ''), String(second ?? ''));
}

export function ordenarEs<T>(
  values: readonly T[],
  valueOf: (value: T) => unknown,
): T[] {
  return [...values].sort((first, second) =>
    compararEs(valueOf(first), valueOf(second)),
  );
}
