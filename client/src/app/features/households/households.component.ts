import { ChangeDetectionStrategy, Component, OnInit, signal, computed } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { HouseholdBase as Household } from '@households_models/HouseholdBase';
import { HouseholdMemberBase as HouseHoldMember } from '@households_models/HouseholdMemberBase';
import { ManualTreeTableComponent, ManualTreeTableConfig } from '@shared/manual-tree-table';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { HouseholdService } from '@households_services/household.service';
import { MetaService } from '@core_services/meta.service';
import { forkJoin } from 'rxjs';
import { ColDef } from 'ag-grid-community';

// Tipo unificado para households y miembros
type HouseHoldTreeRow = (Household | HouseHoldMember) & {
  _treeGroupId?: string;
  _treeGroupLabel?: string;
  _treeDepth?: number;
};

@Component({
  selector: 'app-households',
  imports: [ManualTreeTableComponent],
  templateUrl: './households.component.html',
  styleUrl: './households.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class HouseholdsComponent implements OnInit {
  readonly households = signal<Household[]>([]);
  readonly membersByHousehold = signal<Record<number, HouseHoldMember[]>>({});
  readonly allData = computed<HouseHoldTreeRow[]>(() => {
    const h = this.households();
    const m = Object.values(this.membersByHousehold()).flat();
    return [...h, ...m] as HouseHoldTreeRow[];
  });
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  isFormValid = false;
  readonly columns = signal<DataTableColumn<HouseHoldTreeRow>[]>([]);
  householdsMap: Record<number, string> = {};

  constructor(
    private householdService: HouseholdService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    forkJoin({
      households: this.householdService.getAll(),
      members: this.householdService.getMembersForAll(),
      meta: this.metaService.getMeta('household'),
    }).subscribe({
      next: ({ households, members, meta }) => {
        this.households.set(households.response);
        this.membersByHousehold.set(
          members.response.reduce((acc, member) => {
            const key = member.household_id;
            const list = acc[key] || [];
            list.push(member);
            acc[key] = list;
            return acc;
          }, {} as Record<number, HouseHoldMember[]>)
        );
        this.formFields = this.formFactory.enrichMetadataFields(meta.fields);
        this.columns.set(this.buildColumns(this.formFields));
        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_households');
        this.isLoading.set(false);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<HouseHoldTreeRow>[] {
    return fields.map(field => {
      const col = this.mapToDataTableColumn(field);
      return col as DataTableColumn<HouseHoldTreeRow>;
    });
  }

  private mapToDataTableColumn(field: FormFieldConfig): DataTableColumn<any> {
    let type: DataTableColumn<any>['type'] = 'text';
    if (field.type === 'date') type = 'date';
    else if (field.type === 'checkbox') type = 'category';
    else if (field.type === 'number') type = 'text';
    else if (field.type === 'select') type = 'category';

    return {
      field: field.key,
      header: field.label,
      type,
      sortable: true,
    };
  }

  editHouseHold(houseHold: Household): void {
    this.openDialog(houseHold);
  }

  addHouseHold(): void {
    this.openDialog();
  }

  openDialog(data?: Household): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_household' : 'dialogs.new_household',
        fields: this.formFields,
        initialData: data || {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateHouseHold(result) : this.createHouseHold(result);
      }
    });
  }

  updateHouseHold(houseHold: Household): void {
    this.householdService.update(houseHold.id!, houseHold).subscribe({
      next: (response: ApiResponse<Household>) => {
        const updated = response.response;
        this.households.update(rows => {
          const index = rows.findIndex(h => h.id === updated.id);
          if (index !== -1) {
            const next = [...rows];
            next[index] = updated;
            return next;
          }
          return rows;
        });
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  createHouseHold(houseHold: Household): void {
    this.householdService.create(houseHold).subscribe({
      next: (response: ApiResponse<Household>) => {
        this.households.update(rows => [...rows, response.response]);
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  /** Manejar clic en una fila - solo permitir editar households, no members */
  onRowClicked(row: HouseHoldTreeRow): void {
    // Solo permitir editar si es un household (tiene name)
    if ('name' in row) {
      this.editHouseHold(row);
    }
  }

  /** Configuración para el árbol manual: agrupar por household_id */
  readonly treeConfig: ManualTreeTableConfig<HouseHoldTreeRow> = {
    getId: (row: HouseHoldTreeRow) => row.id!,
    groupBy: (row: HouseHoldTreeRow) => {
      // Para households, usar su propio id como clave de agrupación
      // Para members, usar su household_id como clave de agrupación
      if ('name' in row) {
        return row.id!;
      }
      return (row as HouseHoldMember).household_id;
    },
    groupLabel: (key: string | number) => {
      // Para groups, devolver el nombre del household
      const household = this.households().find(h => h.id === key);
      return household?.name || `Household ${key}`;
    },
  };

  /** Convertir columnas DataTableColumn a ColDef para AG Grid */
  readonly gridColumnDefs = computed<ColDef[]>(() => {
    return this.columns().map(col => ({
      field: col.field,
      headerName: col.header,
      sortable: col.sortable !== false,
      filter: col.filterable !== false,
      cellRenderer: this.cellRendererFor(col),
      formatter: col.formatter,
      type: this.gridColumnType(col.type),
      minWidth: col.minWidth ? this.minWidthInPixels(col.minWidth) : undefined,
      flex: 1,
    }));
  });

  /** Renderizador para celdas */
  private cellRendererFor(col: DataTableColumn<HouseHoldTreeRow>) {
    return (params: any) => {
      if (params.data && '_treeGroupId' in params.data) {
        return params.data._treeGroupLabel;
      }
      const value = params.data?.[col.field];
      if (col.formatter) {
        return col.formatter(value, params.data);
      }
      return String(value ?? '');
    };
  }

  /** Convertir DataTableColumnType a AG Grid column type */
  private gridColumnType(type: string) {
    switch (type) {
      case 'date': return 'dateColumnFilter';
      case 'amount': return 'numberColumnFilter';
      case 'percentage': return 'numberColumnFilter';
      case 'category': return 'setColumnFilter';
      default: return 'textColumnFilter';
    }
  }

  /** Convertir minWidth CSS a píxeles */
  private minWidthInPixels(minWidth: string): number | undefined {
    const value = Number.parseFloat(minWidth);
    if (!Number.isFinite(value)) return undefined;
    return minWidth.endsWith('rem') ? value * 16 : value;
  }
}
