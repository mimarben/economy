import { ChangeDetectionStrategy, Component, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { HouseholdBase as Household } from '@households_models/HouseholdBase';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { HouseholdService } from '@households_services/household.service';
import { MetaService } from '@core_services/meta.service';
import { forkJoin } from 'rxjs';

@Component({
  selector: 'app-households',
  imports: [DataTableComponent],
  templateUrl: './households.component.html',
  styleUrl: './households.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class HouseholdsComponent implements OnInit{
readonly houseHolds = signal<Household[]>([]);
readonly isLoading = signal(false);
readonly errorMessage = signal('');
formFields: FormFieldConfig[]=[]
isFormValid= false
readonly columns = signal<DataTableColumn<Household>[]>([]);

constructor(
          private householdService: HouseholdService,
          private dialog: MatDialog,
          private toastService: ToastService,
          private formFactory: FormFactoryService,
          private metaService: MetaService,
          ){}
  ngOnInit(): void {
    this.loadInitialData();
  }
  private loadInitialData(): void {
    this.isLoading.set(true);
    forkJoin({
      households: this.householdService.getAll(),
      meta: this.metaService.getMeta('household'),
    }).subscribe({
      next: ({ households, meta }) => {
        this.houseHolds.set(households.response);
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
  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<Household>[] {
    return fields.map(field => this.mapToDataTableColumn(field));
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
  editHouseHold(houseHold: Household): void{
    this.openDialog(houseHold)
  }
  addHouseHold():void {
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
      this.houseHolds.update(rows => {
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
    }
  });
  }
  createHouseHold(houseHold: Household): void {
    this.householdService.create(houseHold).subscribe({
    next: (response: ApiResponse<Household>) => {
      this.houseHolds.update(rows => [...rows, response.response]);
      this.toastService.showToast(response, environment.toastType.Success, {});
    },
    error: (err) => {
      this.toastService.showError(err);
    }
  });
  }
}