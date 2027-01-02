import {
  createManualTree,
  filterManualTree,
  flattenVisibleManualTree,
  ManualTreeNode,
  sortManualTree,
} from './manual-tree-table.model';

interface Member {
  id: number;
  householdId: number;
  name: string;
}

describe('manual tree table model', () => {
  const members: Member[] = [
    { id: 1, householdId: 20, name: 'Zoe' },
    { id: 2, householdId: 10, name: 'Ana' },
    { id: 3, householdId: 20, name: 'Luis' },
  ];

  const groupedTree = () =>
    createManualTree(members, {
      kind: 'group',
      getId: row => row.id,
      groupBy: row => row.householdId,
      groupLabel: key => `Household ${key}`,
    });

  it('flattens only expanded nodes and keeps each original row reference', () => {
    const roots = groupedTree();
    const expanded = new Set(roots.map(root => root.id));

    const visible = flattenVisibleManualTree(roots, expanded);

    expect(visible.map(row => row.kind)).toEqual(['group', 'item', 'item', 'group', 'item']);
    expect(visible[1].original).toBe(members[0]);
    expect(visible[2].original).toBe(members[2]);
  });

  it('sorts siblings while keeping each child under its parent', () => {
    const sorted = sortManualTree(groupedTree(), (left, right) => {
      const leftValue = left.kind === 'group' ? left.label : left.original?.name ?? '';
      const rightValue = right.kind === 'group' ? right.label : right.original?.name ?? '';
      return leftValue.localeCompare(rightValue);
    });
    const expanded = new Set(sorted.map(root => root.id));

    const visible = flattenVisibleManualTree(sorted, expanded);

    expect(visible.map(row => row.label || row.original?.name)).toEqual([
      'Household 10',
      'Ana',
      'Household 20',
      'Luis',
      'Zoe',
    ]);
    expect(visible[3].parentId).toBe(visible[2].id);
    expect(visible[4].parentId).toBe(visible[2].id);
  });

  it('keeps ancestors of matching rows and marks them expanded', () => {
    const filtered = filterManualTree(groupedTree(), row => row.name === 'Luis');
    const visible = flattenVisibleManualTree(filtered.nodes, filtered.expandedIds);

    expect(filtered.matchingRows).toBe(1);
    expect(visible.map(row => row.label || row.original?.name)).toEqual([
      'Household 20',
      'Luis',
    ]);
    expect(filtered.expandedIds.has(visible[0].id)).toBeTrue();
    expect(visible[1].original).toBe(members[2]);
  });
});
