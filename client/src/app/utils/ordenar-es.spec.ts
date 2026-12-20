import { compararEs, ordenarEs } from './ordenar-es';

describe('ordenarEs', () => {
  it('orders Spanish accents and numeric segments naturally', () => {
    expect(ordenarEs(['Cuenta 10', 'Ñandú', 'Cuenta 2', 'Nube'], value => value))
      .toEqual(['Cuenta 2', 'Cuenta 10', 'Nube', 'Ñandú']);
    expect(compararEs('Árbol', 'arbol')).toBe(0);
  });
});
