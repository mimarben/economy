import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule, DatePipe } from '@angular/common';
import { MatDialog } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';

import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { AccountService } from '@finance_services/account.service';
import { Transfer, TransferService } from '@finance_services/transfer.service';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { ToastService } from '@core_services/toast.service';

@Component({
  selector: 'app-transfers',
  standalone: true,
  imports: [CommonModule, TranslateModule, ...MATERIAL_IMPORTS],
  providers: [DatePipe],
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
  readonly displayedColumns = ['date', 'from', 'to', 'amount', 'description', 'actions'];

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
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: 'transfers.create',
        fields: [
          { key: 'date', label: 'labels.date', type: 'date', required: true, defaultValue: new Date() },
          {
            key: 'from_account_id',
            label: 'transfers.from',
            type: 'select',
            required: true,
            options: this.accounts().map(account => ({ value: account.id, label: account.name })),
          },
          {
            key: 'to_account_id',
            label: 'transfers.to',
            type: 'select',
            required: true,
            options: this.accounts().map(account => ({ value: account.id, label: account.name })),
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
