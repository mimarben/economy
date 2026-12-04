/**
 * Saving Service - Extends BaseCrudService following ISP pattern
 * Provides CRUD operations for Saving entities
 *
 * Implements ICrudService<Saving> through BaseCrudService inheritance
 * @see BaseCrudService for available operations
 */

import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { BaseCrudService } from '@core_services/base-crud.service';
import { ApiResponse } from '@app/models/core/APIResponse';
import { SavingBase as Saving } from '@savings_models/SavingBase';

@Injectable({
  providedIn: 'root'
})
export class SavingService extends BaseCrudService<Saving> {
  /**
   * Initialize the service with HTTP client and API endpoint
   * @param http Angular HttpClient for making HTTP requests
   */
  constructor(protected override http: HttpClient) {
    super(http, 'savings');
  }

  processMatured(): Observable<ApiResponse<{ settled_ids: number[] }>> {
    return this.http.post<ApiResponse<{ settled_ids: number[] }>>(
      `${this.getUrl()}/process-matured`,
      {},
      { headers: this.getHeaders() },
    );
  }
}
