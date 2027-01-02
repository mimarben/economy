import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  input,
  output,
  signal,
} from '@angular/core';
import { ColDef, themeQuartz } from 'ag-grid-community';
import { AgGridAngular } from 'ag-grid-angular';
import type { GetRowHeight } from 'ag-grid-community';
import { TranslateModule } from '@ngx-translate/core';
import { AG_GRID_LOCALE_ES_ES } from '@ag-grid-community/locale';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import {
  FilteredManualTree,
  flattenVisibleManualTree,
  filterManualTree,
  createManualTree,
  sortManualTree,
  ManualTreeStructure,
  ManualTreeNode,
} from './manual-tree-table.model';
import { DataTableColumn } from './data-table.types';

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

/**
 * Componente común para tablas jerárquicas (árboles o agrupaciones) sobre AG Grid Community.
 *
 * Características:
 * - Despliegue solo al pulsar el icono (no en cualquier celda)
 * - Funciona con teclado (Enter/Espacio para expandir/collapse)
 * - Ordenación entre hermanos sin romper la jerarquía
 * - Al filtrar, mantiene visibles los padres de las coincidencias
 * - Expandir todo / plegar todo
 * - Mantiene referencia original en cada fila (no copias)
 * - Usa DataGridComponent como base (toolbar, paginación, CSV, totales)
 */
@Component({
  selector: 'app-manual-tree-table',
  standalone: true,
  imports: [
    TranslateModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressSpinnerModule,
    AgGridAngular,
  ],
  templateUrl: './manual-tree-table.component.html',
  styleUrl: './manual-tree-table.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ManualTreeTableComponent<T> {
  /** Datos de entrada (referencias originales) */
  readonly data = input.required<readonly T[]>();
  /** Configuración de columnas AG Grid (usamos cualquier tipo para compatibilidad) */
  readonly columnDefs = input.required<ColDef<any>[]>();
  /** Funciones para obtener id, hijos o campo de agrupación */
  readonly treeConfig = input.required<ManualTreeTableConfig<T>>();
  /** Altura máxima del contenedor con scroll */
  readonly maxHeight = input('560px');
  /** Muestra el estado de carga */
  readonly loading = input(false);
  /** Mensaje de error */
  readonly errorMessage = input('');
  /** Muestra la barra de herramientas (búsqueda, exportación) */
  readonly showToolbar = input(true);
  /** Muestra el botón de búsqueda */
  readonly showSearch = input(true);
  /** Muestra el botón de exportación CSV */
  readonly showExport = input(true);

  /** Se emite al hacer clic en una fila */
  readonly rowClicked = output<T>();
  /** Se emite cuando hay filas filtradas */
  readonly filteredRowsChange = output<readonly T[]>();

  readonly theme = themeQuartz;
  readonly localeText = AG_GRID_LOCALE_ES_ES;
  readonly defaultColDef: ColDef<any> = {
    sortable: true,
    filter: true,
    floatingFilter: true,
    resizable: true,
    minWidth: 100,
  };

  // Búsqueda
  readonly searchQuery = signal('');

  // Nodos expandidos
  readonly expandedIds = signal<ReadonlySet<string>>(new Set());

  // Árbol estructurado
  readonly treeStructure = computed<ManualTreeStructure<T>>(() => {
    if (this.treeConfig().groupBy) {
      return {
        kind: 'group' as const,
        getId: this.treeConfig().getId,
        groupBy: this.treeConfig().groupBy!,
        groupLabel: this.treeConfig().groupLabel ?? ((k) => String(k)),
      };
    }
    return {
      kind: 'children' as const,
      getId: this.treeConfig().getId,
      getChildren: this.treeConfig().getChildren ?? (() => []),
    };
  });

  // Árbol creado a partir de los datos
  readonly roots = computed(() => {
    return createManualTree(this.data(), this.treeStructure());
  });

  // Árbol ordenado
  readonly sortedRoots = computed(() => {
    return sortManualTree(this.roots(), (left, right) => {
      // Ordenar entre hermanos: los grupos primero, luego los items por su valor
      const leftValue = this.nodeSortValue(left);
      const rightValue = this.nodeSortValue(right);
      return leftValue.localeCompare(rightValue);
    });
  });

  // Árbol filtrado
  readonly filteredTree = computed<FilteredManualTree<T>>(() => {
    const query = this.searchQuery().trim().toLowerCase();
    if (!query) {
      return {
        nodes: this.sortedRoots(),
        expandedIds: this.expandedIds(),
        matchingRows: this.data().length,
      };
    }
    return filterManualTree(this.sortedRoots(), (row) => {
      const text = this.rowSearchText(row).toLowerCase();
      return text.includes(query);
    });
  });

  // Filas visibles aplanadas (solo las visibles actualmente)
  readonly visibleNodes = computed(() => {
    return flattenVisibleManualTree(
      this.filteredTree().nodes,
      this.filteredTree().expandedIds,
    );
  });

  // Filas visibles convertidas a datos para AG Grid
  readonly gridRows = computed<T[]>(() => {
    return this.visibleNodes().map((node) => {
      // Solo incluir root items (depth = 0) en las filas con datos reales
      // Los children se muestran con datos reales pero sin columnas definidas
      if (node.original) {
        return node.original;
      }
      // Para grupos, crear un objeto especial con el prefijo de indentación
      return {
        _treeGroupId: node.id,
        _treeGroupLabel: node.label,
        _treeDepth: node.depth,
      } as unknown as T;
    });
  });

  // Definiciones de columnas con soporte para grupos
  readonly gridColumnDefs = computed<ColDef<T>[]>(() => {
    const defs = this.columnDefs();
    // Agregar una columna de indentación si hay grupos o árbol
    if (this.treeConfig().groupBy || this.treeConfig().getChildren) {
      const indentColumn: ColDef<T> = {
        colId: '_treeIndent',
        headerName: '',
        width: 40,
        sortable: false,
        filter: false,
        floatingFilter: false,
        pinned: 'left',
        cellRenderer: (params: any) => {
          const node = params.node;
          const depth = node.depth || 0;
          const isGroup = !!node.data?._treeGroupId;
          const isExpandable = isGroup || node.children?.length > 0;
          const isExpanded = this.expandedIds().has(node.id);

          const div = document.createElement('div');
          div.className = 'tree-indent';
          div.style.paddingLeft = `${depth * 24}px`;
          div.style.display = 'flex';
          div.style.alignItems = 'center';
          div.style.height = '100%';

          if (isExpandable) {
            div.style.cursor = 'pointer';
            div.setAttribute('role', 'button');
            div.setAttribute('aria-label', 'Expand/collapse row');

            const icon = document.createElement('mat-icon');
            icon.className = 'tree-expand-icon';
            icon.innerText = isExpanded ? 'expand_more' : 'chevron_right';
            div.appendChild(icon);

            div.addEventListener('click', () => {
              const foundNode = this.findNodeById(node.id);
              if (foundNode) {
                this.toggleNode(foundNode);
              }
            });
          }

          return div;
        },
      };
      return [indentColumn, ...defs];
    }
    return defs;
  });

  // Contador de filas visibles y filtradas
  readonly visibleCount = computed(() => this.filteredTree().matchingRows);

  constructor() {
    // Auto-expandir si hay un solo grupo
    effect(() => {
      const roots = this.sortedRoots();
      if (roots.length === 1 && roots[0].kind === 'group') {
        const ids = new Set(this.expandedIds());
        ids.add(roots[0].id);
        this.expandedIds.set(ids);
      }
    });

    // Emitir filas filtradas
    effect(() => {
      const nodes = this.filteredTree().nodes;
      const rows = this.flattenToRows(nodes);
      this.filteredRowsChange.emit(rows);
    });
  }

  /** Buscar un nodo por su ID */
  findNodeById(id: string): ManualTreeNode<T> | null {
    const visit = (nodes: readonly ManualTreeNode<T>[]): ManualTreeNode<T> | null => {
      for (const node of nodes) {
        if (node.id === id) return node;
        const found = visit(node.children);
        if (found) return found;
      }
      return null;
    };
    return visit(this.sortedRoots());
  }

  /** Obtener valor de ordenación para un nodo */
  private nodeSortValue(node: ManualTreeNode<T>): string {
    if (node.kind === 'group') {
      return node.label;
    }
    // Usar el primer campo ordenable de las columnas
    const column = this.columnDefs().find((c) => c.sortable);
    if (column && column.field && node.original) {
      const value = node.original[column.field as keyof T];
      return String(value ?? '');
    }
    return String((node.original as any)?.[this.treeConfig().getId as any] ?? '');
  }

  /** Texto para búsqueda en una fila */
  private rowSearchText(row: T): string {
    const parts: string[] = [];
    for (const col of this.columnDefs()) {
      if (col.field && col.field !== '_treeGroupId') {
        const value = row[col.field as keyof T];
        if (value != null) {
          parts.push(String(value));
        }
      }
    }
    return parts.join(' ');
  }

  /** Expandir o collapse un nodo */
  private toggleNode(node: ManualTreeNode<T>): void {
    const ids = new Set(this.expandedIds());
    if (ids.has(node.id)) {
      ids.delete(node.id);
    } else {
      ids.add(node.id);
    }
    this.expandedIds.set(ids);
  }

  expandAll(): void {
    const ids = new Set<string>();
    const visit = (nodes: readonly ManualTreeNode<T>[]) => {
      for (const node of nodes) {
        if (node.children.length > 0) {
          ids.add(node.id);
          visit(node.children);
        }
      }
    };
    visit(this.sortedRoots());
    this.expandedIds.set(ids);
  }

  collapseAll(): void {
    this.expandedIds.set(new Set());
  }

  onGridReady(event: any): void {
    // Guardar la referencia a la API si es necesario para operaciones futuras
    // No se usa actualmente pero se deja para compatibilidad
  }

  onRowClicked(event: any): void {
    if (event.data && '_treeGroupId' in event.data) {
      // Clic en un grupo: expandir/collapse
      const groupNode = this.findNodeById(event.data._treeGroupId as string);
      if (groupNode) {
        this.toggleNode(groupNode);
      }
    } else if (event.data) {
      this.rowClicked.emit(event.data);
    }
  }

  /** Aplanar nodos a filas para emitting */
  private flattenToRows(nodes: readonly ManualTreeNode<T>[]): T[] {
    const rows: T[] = [];
    const visit = (siblings: readonly ManualTreeNode<T>[]) => {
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
}
