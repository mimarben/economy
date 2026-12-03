/**
 * Investment Log Service - Extends BaseCrudService following ISP pattern
 * Provides CRUD operations for InvestmentLog entities
 *
 * Implements ICrudService<InvestmentLog> through BaseCrudService inheritance
 * @see BaseCrudService for available operations
 */

import { Injectable } from '@angular/core';
import { BaseCrudService } from '@core_services/base-crud.service';
import { HttpClient } from '@angular/common/http';
import { InvestmentLogBase as InvestmentLog } from '@investments_models/InvestmentLogBase';
import { ApiResponse } from '@app/models/core/APIResponse';
import { Observable } from 'rxjs';

export interface InvestmentTransfer {
  date: string;
  source_leg_id: number;
  target_leg_id: number;
  source_quantity: number | string;
  target_quantity: number | string;
  note?: string | null;
}

@Injectable({
  providedIn: 'root'
})
export class InvestmentLogService extends BaseCrudService<InvestmentLog> {
  /**
   * Initialize the service with HTTP client and API endpoint
   * @param http Angular HttpClient for making HTTP requests
   */
  constructor(protected override http: HttpClient) {
    super(http, 'investment_logs');
  }

  transfer(data: InvestmentTransfer): Observable<ApiResponse<InvestmentLog[]>> {
    return this.http.post<ApiResponse<InvestmentLog[]>>(`${this.getUrl()}/transfer`, data, {
      headers: this.getHeaders(),
    });
  }
}
