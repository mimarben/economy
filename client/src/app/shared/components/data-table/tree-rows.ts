export interface TreeRow<T> {
  treeId: string;
  parentId: string | null;
  level: number;
  source: T;
  [key: string]: unknown;
}

export type TreeRowFields<T> = (source: T) => Readonly<Record<string, unknown>>;

const defaultTreeRowFields = <T>(source: T): Readonly<Record<string, unknown>> =>
  typeof source === 'object' && source !== null
    ? source as Readonly<Record<string, unknown>>
    : {};

export function flattenTreeRows<T>(
  roots: readonly T[],
  getId: (source: T) => string | number,
  getChildren: (source: T) => readonly T[],
  openIds: ReadonlySet<string>,
  fields: TreeRowFields<T> = defaultTreeRowFields,
): TreeRow<T>[] {
  const rows: TreeRow<T>[] = [];

  const visit = (source: T, parentId: string | null, level: number): void => {
    const treeId = String(getId(source));
    rows.push({ ...fields(source), treeId, parentId, level, source });
    if (!openIds.has(treeId)) return;
    for (const child of getChildren(source)) visit(child, treeId, level + 1);
  };

  for (const root of roots) visit(root, null, 0);
  return rows;
}

export function filterTreeRows<T>(
  rows: readonly TreeRow<T>[],
  matches: (row: TreeRow<T>) => boolean,
): TreeRow<T>[] {
  const matchingIds = new Set(rows.filter(matches).map(row => row.treeId));
  const byId = new Map(rows.map(row => [row.treeId, row]));

  for (const row of rows) {
    if (!matchingIds.has(row.treeId)) continue;
    let parentId = row.parentId;
    while (parentId !== null) {
      matchingIds.add(parentId);
      parentId = byId.get(parentId)?.parentId ?? null;
    }
  }
  return rows.filter(row => matchingIds.has(row.treeId));
}

export function reorderTreeRows<T>(rows: readonly TreeRow<T>[]): TreeRow<T>[] {
  const children = new Map<string | null, TreeRow<T>[]>();
  for (const row of rows) {
    const siblings = children.get(row.parentId) ?? [];
    siblings.push(row);
    children.set(row.parentId, siblings);
  }

  const ordered: TreeRow<T>[] = [];
  const visit = (parentId: string | null): void => {
    for (const row of children.get(parentId) ?? []) {
      ordered.push(row);
      visit(row.treeId);
    }
  };
  visit(null);
  return ordered;
}
