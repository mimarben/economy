import { isDividendCategoryName, isTransferCategoryName } from './import-category.utils';

describe('import category names', () => {
  it('recognizes only dividend categories as requiring an investment product', () => {
    expect(isDividendCategoryName('Dividendos (inversión)')).toBeTrue();
    expect(isDividendCategoryName('Dividendos')).toBeTrue();
    expect(isDividendCategoryName('Intereses (cuenta)')).toBeFalse();
    expect(isDividendCategoryName('Intereses/Dividendos')).toBeFalse();
  });

  it('recognizes transfer category labels without relying on a fixed database id', () => {
    expect(isTransferCategoryName('Traspasos')).toBeTrue();
    expect(isTransferCategoryName('Transfers')).toBeTrue();
    expect(isTransferCategoryName('Intereses/Dividendos')).toBeFalse();
  });
});
