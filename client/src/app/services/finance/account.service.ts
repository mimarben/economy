/**
 * Account Service - Extends BaseCrudService following ISP pattern
 * Provides CRUD operations for Account entities
 *
 * Implements ICrudService<Account> through BaseCrudService inheritance
 * @see BaseCrudService for available operations
 */

import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { ApiResponse } from '@app/models/core/APIResponse';
import { BaseCrudService } from '@core_services/base-crud.service';

@Injectable({
  providedIn: 'root'
})
export class AccountService extends BaseCrudService<Account> {
  /**
   * Initialize the service with HTTP client and API endpoint
   * @param http Angular HttpClient for making HTTP requests
   */
  constructor(protected override http: HttpClient) {
    super(http, 'accounts');
  }

  getBalanceHistory(accountId: number): Observable<ApiResponse<AccountBalanceLog[]>> {
    return this.http.get<ApiResponse<AccountBalanceLog[]>>(
      `${this.getUrl()}/${accountId}/balance-history`,
    );
  }

  recalculateBalance(accountId: number): Observable<ApiResponse<{ balance: number }>> {
    return this.http.post<ApiResponse<{ balance: number }>>(
      `${this.getUrl()}/${accountId}/recalculate-balance`,
      {},
    );
  }

  reconcileBalance(
    accountId: number,
    balance: number,
    balanceDate: string,
    balanceNote?: string | null,
  ): Observable<ApiResponse<Account>> {
    return this.http.post<ApiResponse<Account>>(
      `${this.getUrl()}/${accountId}/reconcile-balance`,
      {
        balance,
        balance_date: balanceDate,
        balance_note: balanceNote,
      },
    );
  }
}

export interface AccountBalanceLog {
  id: number;
  date: string;
  balance_before: number | null;
  amount: number;
  balance_after: number;
  source: string;
  reference_id: number | null;
  note: string | null;
  account_id: number;
}
