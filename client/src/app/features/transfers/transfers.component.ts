import { Component, OnInit, inject, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';

import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { AccountService } from '@finance_services/account.service';
import { Transfer, TransferService } from '@finance_services/transfer.service';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { ToastService } from '@core_services/toast.service';
import { DataTableComponent } from '@app/shared/components/data-table/data-table.component';
import { DataTableColumn } from '@app/shared/components/data-table/data-table.types';

@Component({
  selector: 'app-transfers',
  standalone: true,
  imports: [TranslateModule, DataTableComponent, ...MATERIAL_IMPORTS],
  templateUrl: './transfers.component.html',
  styleUrl: './transfers.component.scss',
})
export class TransfersComponent implements OnInit {
  private readonly transferService = inject(TransferService);
  private readonly accountService = inject(AccountService);
  private readonly dialog = inject(MatDialog);
  private readonly toast = inject(ToastService);

  readonly transfers = signal<Transfer[]>([]);
  readonly accounts = signal<Account[]>([]);
  readonly loading = signal(true);
  readonly columns: DataTableColumn<Transfer>[] = [
    { field: 'date', header: 'labels.date', type: 'date' },
    {
      field: 'from_account_id',
      header: 'transfers.from',
      type: 'text',
      formatter: (_value, row) => this.accountName(row.from_account_id),
    },
    {
      field: 'to_account_id',
      header: 'transfers.to',
      type: 'text',
      formatter: (_value, row) => this.accountName(row.to_account_id),
    },
    { field: 'amount', header: 'labels.amount', type: 'amount', tone: 'neutral' },
    { field: 'description', header: 'labels.description', type: 'text' },
  ];

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.transferService.getAll().subscribe({
      next: (response) => {
        this.transfers.set(response.response ?? []);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
    this.accountService.getAll().subscribe({
      next: (response) => this.accounts.set(response.response ?? []),
    });
  }

  accountName(accountId: number): string {
    return this.accounts().find(account => account.id === accountId)?.name
      ?? `#${accountId}`;
  }

  openCreate(): void {
    const accounts = this.accounts();
    const reconciledAccounts = accounts.filter(account => account.balance_reconciled === true);
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: 'transfers.create',
        description: accounts.some(account => account.balance_reconciled !== true)
          ? 'transfers.reconciled_accounts_required'
          : undefined,
        fields: [
          { key: 'date', label: 'labels.date', type: 'date', required: true, defaultValue: new Date() },
          {
            key: 'from_account_id',
            label: 'transfers.from',
            type: 'select',
            required: true,
            options: reconciledAccounts.map(account => ({ value: account.id, label: account.name })),
          },
          {
            key: 'to_account_id',
            label: 'transfers.to',
            type: 'select',
            required: true,
            options: reconciledAccounts.map(account => ({ value: account.id, label: account.name })),
          },
          { key: 'amount', label: 'labels.amount', type: 'number', required: true, min: 0.01 },
          { key: 'description', label: 'labels.description', type: 'text' },
        ],
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (!result) return;
      if (result.from_account_id === result.to_account_id) {
        this.toast.error('transfers.same_account');
        return;
      }
      this.transferService.create(result).subscribe({
        next: (response) => {
          this.toast.showToast(response, 'success', {});
          this.load();
        },
        error: (error) => this.toast.showError(error),
      });
    });
  }

  deleteTransfer(transfer: Transfer): void {
    if (!transfer.id) return;
    this.transferService.delete(transfer.id).subscribe({
      next: () => this.load(),
      error: (error) => this.toast.showError(error),
    });
  }
}
