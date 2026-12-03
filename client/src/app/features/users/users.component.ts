import { ChangeDetectionStrategy, Component, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';

import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { UserService } from '@users_services/user.service';
import { UserBase as User } from '@users_models/UserBase';
import { ApiResponse } from '@app/models/core/APIResponse';
import { UserFromDialogComponent } from './user-form-dialog/user-form-dialog.component';

@Component({
  selector: 'app-users',
  standalone: true,
  imports: [DataTableComponent, TranslateModule],
  templateUrl: './users.component.html',
  styleUrl: './users.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class UsersComponent implements OnInit {
  readonly users = signal<User[]>([]);
  readonly isLoading = signal(true);
  readonly errorMessage = signal('');
  details = '';
  readonly columns = signal<DataTableColumn<User>[]>([
    { field: 'id', header: 'labels.id', type: 'text', sortable: true },
    { field: 'name', header: 'labels.name', type: 'text', sortable: true },
    { field: 'surname1', header: 'labels.first_surname', type: 'text', sortable: true },
    { field: 'surname2', header: 'labels.second_surname', type: 'text', sortable: true },
    { field: 'dni', header: 'labels.dni', type: 'text', sortable: true },
    { field: 'email', header: 'labels.email', type: 'text', sortable: true },
    { field: 'active', header: 'labels.active', type: 'category', sortable: true, formatter: (value) => (value ? 'labels.yes' : 'labels.no') },
    { field: 'telephone', header: 'labels.telephone', type: 'text', sortable: true },
    { field: 'role', header: 'labels.role', type: 'category', sortable: true, formatter: (role) => role ? `enum.role.${role}` : '' },
    {
      field: 'accounts' as Extract<keyof User, string>,
      header: 'labels.accounts',
      type: 'text',
      sortable: false,
      formatter: (value: unknown) => {
        const accounts = value as { id: number; name: string }[] | null | undefined;
        if (!accounts?.length) return 'labels.none';
        const names = accounts.map(a => a.name).filter(Boolean);
        return names.length <= 2 ? names.join(', ') : `${names.slice(0, 2).join(', ')} +${names.length - 2}`;
      },
    },
  ]);

  constructor(
    private userService: UserService,
    private dialog: MatDialog,
  ) {}

  ngOnInit(): void {
    this.loadUsers();
  }

  loadUsers(): void {
    this.isLoading.set(true);
    this.userService.getUsers().subscribe({
      next: (data: ApiResponse<User[]>) => {
        if (Array.isArray(data.response)) {
          this.users.set(data.response);
          this.errorMessage.set('');
        } else {
          this.errorMessage.set('crud.load_users');
          this.users.set([]);
        }
        this.details = data.details;
        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_users');
        this.users.set([]);
        this.isLoading.set(false);
      },
    });
  }

  editUser(user: User): void {
    const userData = { ...user };
    const dialogRef = this.dialog.open(UserFromDialogComponent, {
      width: 'auto',
      height: 'auto',
      disableClose: true,
      data: userData,
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        const index = this.users().findIndex((u) => u.id === result.id);
        if (index !== -1) {
          this.users.update(arr => {
            const updatedUsers = [...arr];
            updatedUsers[index] = result;
            return updatedUsers;
          });
        }
      }
    });
  }

  addUser(): void {
    const userData = {
      id: null,
      name: '',
      surname1: '',
      surname2: '',
      dni: '',
      email: '',
      active: true,
      telephone: '',
      role: 'user',
      password: '',
    };

    const dialogRef = this.dialog.open(UserFromDialogComponent, {
      width: 'auto',
      height: 'auto',
      disableClose: true,
      data: userData,
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        this.users.update(arr => [result, ...arr]);
      }
    });
  }
}