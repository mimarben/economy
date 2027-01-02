import { ChangeDetectionStrategy, Component, OnInit, computed, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { HouseholdBase as Household } from '@households_models/HouseholdBase';
import { HouseholdMemberBase as HouseHoldMember } from '@households_models/HouseholdMemberBase';
import { UserBase as User } from '@users_models/UserBase';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn, DataTableTreeConfig } from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { HouseholdService } from '@households_services/household.service';
import { HouseholdMemberService } from '@households_services/household-member.service';
import { UserService } from '@users_services/user.service';
import { MetaService } from '@core_services/meta.service';
import { forkJoin, of } from 'rxjs';
import { catchError } from 'rxjs/operators';

type HouseholdTreeRow = Household & { role?: string; active?: boolean };

@Component({
  selector: 'app-households',
  imports: [DataTableComponent],
  templateUrl: './households.component.html',
  styleUrl: './households.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class HouseholdsComponent implements OnInit{
readonly houseHolds = signal<Household[]>([]);
readonly members = signal<HouseHoldMember[]>([]);
readonly users = signal<User[]>([]);
readonly isLoading = signal(false);
readonly errorMessage = signal('');
formFields: FormFieldConfig[]=[]
isFormValid= false
readonly columns = signal<DataTableColumn<HouseholdTreeRow>[]>([]);

constructor(
          private householdService: HouseholdService,
          private householdMemberService: HouseholdMemberService,
          private userService: UserService,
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
      members: this.householdMemberService.getAll().pipe(catchError(() => of({ response: [] as HouseHoldMember[] }))),
      users: this.userService.getUsers().pipe(catchError(() => of({ response: [] as User[] }))),
      meta: this.metaService.getMeta('household'),
    }).subscribe({
      next: ({ households, members, users, meta }) => {
        this.houseHolds.set(households.response);
        this.members.set(members.response);
        this.users.set(users.response);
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
  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<HouseholdTreeRow>[] {
    const columns = fields.map(field => this.mapToDataTableColumn(field) as DataTableColumn<HouseholdTreeRow>);
    if (!columns.some(column => column.field === 'role')) {
      columns.push({ field: 'role', header: 'fields.role', type: 'text', sortable: true });
    }
    return columns;
  }

  readonly householdRows = computed(() => this.houseHolds() as HouseholdTreeRow[]);

  readonly treeConfig: DataTableTreeConfig<HouseholdTreeRow> = {
    getId: row => row.role ? `member:${row.id}` : `household:${row.id}`,
    getChildren: row => row.role
      ? []
      : this.members().filter(member => member.household_id === row.id) as unknown as HouseholdTreeRow[],
    rowFields: row => {
      if (!row.role) return row as unknown as Readonly<Record<string, unknown>>;
      const member = row as unknown as HouseHoldMember;
      const user = this.users().find(candidate => candidate.id === member.user_id);
      return {
        ...(member as unknown as Readonly<Record<string, unknown>>),
        name: [user?.name, user?.surname1, user?.surname2].filter(Boolean).join(' '),
        role: member.role ?? '',
        active: member.active,
      };
    },
  };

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
