import { filterTreeRows, flattenTreeRows, reorderTreeRows, TreeRow } from './tree-rows';

interface Item {
  id: string;
  parentId: string | null;
  name: string;
}

const rootA: Item = { id: 'a', parentId: null, name: 'A' };
const childA2: Item = { id: 'a-2', parentId: 'a', name: 'A2' };
const childA1: Item = { id: 'a-1', parentId: 'a', name: 'A1' };
const rootB: Item = { id: 'b', parentId: null, name: 'B' };
const childB1: Item = { id: 'b-1', parentId: 'b', name: 'B1' };

const children = (item: Item): readonly Item[] => {
  if (item.id === 'a') return [childA2, childA1];
  if (item.id === 'b') return [childB1];
  return [];
};

describe('tree-rows', () => {
  it('flattens open branches while preserving the original source reference', () => {
    const rows = flattenTreeRows(
      [rootA, rootB],
      item => item.id,
      children,
      new Set(['a']),
      item => ({ name: item.name }),
    );

    expect(rows.map(row => row.treeId)).toEqual(['a', 'a-2', 'a-1', 'b']);
    expect(rows[0].level).toBe(0);
    expect(rows[1].level).toBe(1);
    expect(rows[1].parentId).toBe('a');
    expect(rows[1].source).toBe(childA2);
    expect(rows[1]['name']).toBe('A2');
  });

  it('reorders every child immediately after its parent and preserves sibling order', () => {
    const rows: TreeRow<Item>[] = [
      { treeId: 'b-1', parentId: 'b', level: 1, source: childB1 },
      { treeId: 'a-1', parentId: 'a', level: 1, source: childA1 },
      { treeId: 'b', parentId: null, level: 0, source: rootB },
      { treeId: 'a', parentId: null, level: 0, source: rootA },
      { treeId: 'a-2', parentId: 'a', level: 1, source: childA2 },
    ];

    expect(reorderTreeRows(rows).map(row => row.treeId)).toEqual([
      'b', 'b-1', 'a', 'a-1', 'a-2',
    ]);
  });

  it('keeps all ancestors when a child matches', () => {
    const rows = flattenTreeRows([rootA], item => item.id, children, new Set(['a']));

    expect(filterTreeRows(rows, row => row.source.id === 'a-1').map(row => row.treeId))
      .toEqual(['a', 'a-1']);
  });
});
