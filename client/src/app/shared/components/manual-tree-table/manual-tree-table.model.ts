export type ManualTreeId = string | number;

export type ManualTreeStructure<T> =
  | {
      kind: 'children';
      getId: (row: T) => ManualTreeId;
      getChildren: (row: T) => readonly T[];
    }
  | {
      kind: 'group';
      getId: (row: T) => ManualTreeId;
      groupBy: (row: T) => ManualTreeId;
      groupLabel: (key: ManualTreeId) => string;
    };

export interface ManualTreeNode<T> {
  readonly id: string;
  readonly kind: 'item' | 'group';
  readonly original: T | null;
  readonly label: string;
  readonly parentId: string | null;
  readonly depth: number;
  readonly children: readonly ManualTreeNode<T>[];
}

export interface FilteredManualTree<T> {
  readonly nodes: readonly ManualTreeNode<T>[];
  readonly expandedIds: ReadonlySet<string>;
  readonly matchingRows: number;
}

export function createManualTree<T>(
  rows: readonly T[],
  structure: ManualTreeStructure<T>,
): readonly ManualTreeNode<T>[] {
  if (structure.kind === 'group') {
    const groups = new Map<ManualTreeId, T[]>();
    for (const row of rows) {
      const key = structure.groupBy(row);
      const members = groups.get(key) ?? [];
      members.push(row);
      groups.set(key, members);
    }

    const seenIds = new Set<string>();
    return [...groups].map(([key, members]) => {
      const id = `group:${typeof key}:${String(key)}`;
      const children = members.map((original) =>
        createItemNode(original, structure.getId(original), id, 1, seenIds),
      );
      return {
        id,
        kind: 'group',
        original: null,
        label: structure.groupLabel(key),
        parentId: null,
        depth: 0,
        children,
      };
    });
  }

  const seenIds = new Set<string>();
  const createChildren = (
    items: readonly T[],
    parentId: string | null,
    depth: number,
  ): ManualTreeNode<T>[] =>
    items.map((original) => {
      const idValue = structure.getId(original);
      const id = itemId(idValue);
      if (seenIds.has(id)) {
        throw new Error(`Manual tree row id must be unique: ${String(idValue)}`);
      }
      seenIds.add(id);
      return {
        id,
        kind: 'item',
        original,
        label: '',
        parentId,
        depth,
        children: createChildren(structure.getChildren(original), id, depth + 1),
      };
    });

  return createChildren(rows, null, 0);
}

export function sortManualTree<T>(
  nodes: readonly ManualTreeNode<T>[],
  compare: (left: ManualTreeNode<T>, right: ManualTreeNode<T>) => number,
): readonly ManualTreeNode<T>[] {
  return nodes
    .map((node, index) => ({ node, index }))
    .sort((left, right) => compare(left.node, right.node) || left.index - right.index)
    .map(({ node }) => ({
      ...node,
      children: sortManualTree(node.children, compare),
    }));
}

export function filterManualTree<T>(
  nodes: readonly ManualTreeNode<T>[],
  matches: (row: T) => boolean,
): FilteredManualTree<T> {
  const expandedIds = new Set<string>();
  let matchingRows = 0;

  const visit = (siblings: readonly ManualTreeNode<T>[]): ManualTreeNode<T>[] => {
    const filtered: ManualTreeNode<T>[] = [];
    for (const node of siblings) {
      const children = visit(node.children);
      const matchesRow = node.original !== null && matches(node.original);
      if (matchesRow) {
        matchingRows += 1;
      }
      if (!matchesRow && children.length === 0) {
        continue;
      }
      if (children.length > 0) {
        expandedIds.add(node.id);
      }
      filtered.push({ ...node, children });
    }
    return filtered;
  };

  return {
    nodes: visit(nodes),
    expandedIds,
    matchingRows,
  };
}

export function flattenVisibleManualTree<T>(
  nodes: readonly ManualTreeNode<T>[],
  expandedIds: ReadonlySet<string>,
): readonly ManualTreeNode<T>[] {
  const visible: ManualTreeNode<T>[] = [];
  const visit = (siblings: readonly ManualTreeNode<T>[]): void => {
    for (const node of siblings) {
      visible.push(node);
      if (expandedIds.has(node.id)) {
        visit(node.children);
      }
    }
  };
  visit(nodes);
  return visible;
}

export function manualTreeRows<T>(
  nodes: readonly ManualTreeNode<T>[],
): readonly T[] {
  const rows: T[] = [];
  const visit = (siblings: readonly ManualTreeNode<T>[]): void => {
    for (const node of siblings) {
      if (node.original !== null) {
        rows.push(node.original);
      }
      visit(node.children);
    }
  };
  visit(nodes);
  return rows;
}

function createItemNode<T>(
  original: T,
  idValue: ManualTreeId,
  parentId: string,
  depth: number,
  seenIds: Set<string>,
): ManualTreeNode<T> {
  const id = itemId(idValue);
  if (seenIds.has(id)) {
    throw new Error(`Manual tree row id must be unique: ${String(idValue)}`);
  }
  seenIds.add(id);
  return {
    id,
    kind: 'item',
    original,
    label: '',
    parentId,
    depth,
    children: [],
  };
}

function itemId(id: ManualTreeId): string {
  return `item:${typeof id}:${String(id)}`;
}

export interface ManualTreeTableConfig<T> {
  /** Función para obtener el ID de una fila */
  getId: (row: T) => string | number;
  /** Función para obtener los hijos (para árboles) o agrupar (para grupos) */
  getChildren?: (row: T) => readonly T[];
  /** Función para agrupar filas por un campo */
  groupBy?: (row: T) => string | number;
  /** Función para obtener la etiqueta de un grupo */
  groupLabel?: (key: string | number) => string;
}
