/**
 * Income Service - Extends BaseCrudService following ISP pattern
 * Provides CRUD operations for Income entities
 *
 * Implements ICrudService<Income> through BaseCrudService inheritance
 * @see BaseCrudService for available operations
 */

import { Injectable } from '@angular/core';
import { BaseCrudService } from '@core_services/base-crud.service';
import { HttpClient, HttpParams } from '@angular/common/http';
import { IncomeBase as Income } from '@incomes_models/IncomeBase';
import { WithAuditFields } from '@app/models/core/Auditable';
import { ApiResponse } from '@app/models/core/APIResponse';
import { EMPTY, Observable, expand, reduce } from 'rxjs';

@Injectable({
  providedIn: 'root'
})
export class IncomeService extends BaseCrudService<Income> {
  /**
   * Initialize the service with HTTP client and API endpoint
   * @param http Angular HttpClient for making HTTP requests
   */
  constructor(protected override http: HttpClient) {
    super(http, 'incomes');
  }

  getAllForAnalysis(): Observable<WithAuditFields<Income>[]> {
    const pageSize = 1000;
    const getPage = (page: number) => this.http.get<ApiResponse<WithAuditFields<Income>[]>>(
      this.getUrl(),
      { params: new HttpParams().set('page', page).set('per_page', pageSize) },
    );

    return getPage(1).pipe(
      expand((result, index) => result.response.length === pageSize ? getPage(index + 2) : EMPTY),
      reduce((incomes, result) => incomes.concat(result.response), [] as WithAuditFields<Income>[]),
    );
  }
}
