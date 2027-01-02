import { ChangeDetectionStrategy, Component, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { HouseholdMemberBase as HouseHoldMember } from '@households_models/HouseholdMemberBase';
import { UserBase as User } from '@users_models/UserBase';
import { HouseholdBase as Household } from '@households_models/HouseholdBase';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn, DataTableFilterOption } from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { HouseholdMemberService } from '@households_services/household-member.service';
import { UserService } from '@users_services/user.service';
import { HouseholdService } from '@households_services/household.service';
import { MetaService } from '@core_services/meta.service';

@Component({
  selector: 'app-householdmembers',
  imports: [DataTableComponent],
  templateUrl: './household-members.component.html',
  styleUrl: './household-members.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class HouseholdmembersComponent implements OnInit {
  readonly houseHoldsMembers = signal<HouseHoldMember[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  isFormValid = false;
  readonly columns = signal<DataTableColumn<HouseHoldMember>[]>([]);
  householdsMap: Record<number, string> = {};
  usersMap: Record<number, string> = {};

  constructor(
    private householdmemberService: HouseholdMemberService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private householdService: HouseholdService,
    private userService: UserService,
    private metaService: MetaService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    forkJoin({
      members: this.householdmemberService.getAll(),
      meta: this.metaService.getMeta('household-member'),
      households: this.householdService.getAll(),
      users: this.userService.getUsers(),
    }).subscribe({
      next: ({ members, meta, households, users }) => {
        this.houseHoldsMembers.set(members.response);

        this.householdsMap = Object.fromEntries(
          households.response.map((h: Household) => [h.id, h.name])
        );
        this.usersMap = Object.fromEntries(
          users.response.map((u: User) => [u.id, `${u.name} ${u.surname1} ${u.surname2}`])
        );

        const relationOptions = {
          household: households.response.map((h: Household) => ({ value: h.id as number, label: h.name })),
          user: users.response.map((u: User) => ({ value: u.id as number, label: `${u.name} ${u.surname1} ${u.surname2}` })),
        };

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions);
        this.columns.set(this.buildColumns(this.formFields));
        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_household_members');
        this.isLoading.set(false);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<HouseHoldMember>[] {
    return fields.map(field => {
      const col = this.mapToDataTableColumn(field);
      if (col.field === 'user_id') {
        col.formatter = (v: unknown) => this.usersMap[v as number] ?? String(v);
        col.filterOptions = Object.entries(this.usersMap).map(([id, label]) => ({
          value: Number(id),
          label,
        }));
      }
      if (col.field === 'household_id') {
        col.formatter = (v: unknown) => this.householdsMap[v as number] ?? String(v);
        col.filterOptions = Object.entries(this.householdsMap).map(([id, label]) => ({
          value: Number(id),
          label,
        }));
      }
      return col;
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

  editHouseHoldMember(householdmember: HouseHoldMember) {
    this.openDialog(householdmember);
  }

  addHouseHoldMember() {
    this.openDialog();
  }

  openDialog(data?: HouseHoldMember): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_household_member' : 'dialogs.new_household_member',
        fields: this.formFields,
        initialData: data || {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateHouseHoldMember(result) : this.createHouseHoldMember(result);
      }
    });
  }

  updateHouseHoldMember(householdMember: HouseHoldMember): void {
    const payload = this.normalizeMember(householdMember);
    this.householdmemberService.update(payload.id!, payload).subscribe({
      next: (response: ApiResponse<HouseHoldMember>) => {
        const updated = response.response;
        this.houseHoldsMembers.update(rows => {
          const index = rows.findIndex((h) => h.id === updated.id);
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

  createHouseHoldMember(householdMember: HouseHoldMember): void {
    const payload = this.normalizeMember(householdMember);
    this.householdmemberService.create(payload).subscribe({
      next: (response: ApiResponse<HouseHoldMember>) => {
        this.houseHoldsMembers.update(rows => [...rows, response.response]);
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  deleteHouseHoldMember(householdMember: HouseHoldMember): void {
    this.householdmemberService.delete(householdMember.id!).subscribe({
      next: response => {
        this.houseHoldsMembers.update(rows => rows.filter(row => row.id !== householdMember.id));
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: err => this.toastService.showError(err),
    });
  }

  private normalizeMember(member: HouseHoldMember): HouseHoldMember {
    return {
      ...member,
      household_id: Number(member.household_id),
      user_id: Number(member.user_id),
    };
  }
}
