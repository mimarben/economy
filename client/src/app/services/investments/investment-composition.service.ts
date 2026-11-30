import { HttpClient } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ApiResponse } from '@app/models/core/APIResponse';
import { environment } from '@env/environment';
import {
  CompositionSummary,
  CompositionUpsert,
  InvestmentComposition
} from '@investments_models/InvestmentComposition';

/** Composition of a catalog instrument (carteras, fund-of-funds). */
@Injectable({ providedIn: 'root' })
export class InvestmentCompositionService {
  constructor(private http: HttpClient) {}

  getCurrent(instrumentId: number): Observable<ApiResponse<InvestmentComposition[]>> {
    return this.http.get<ApiResponse<InvestmentComposition[]>>(
      `${environment.apiUrl}/instruments/${instrumentId}/composition`
    );
  }

  getHistory(instrumentId: number): Observable<ApiResponse<InvestmentComposition[]>> {
    return this.http.get<ApiResponse<InvestmentComposition[]>>(
      `${environment.apiUrl}/instruments/${instrumentId}/composition/history`
    );
  }

  replace(
    instrumentId: number,
    payload: CompositionUpsert
  ): Observable<ApiResponse<CompositionSummary>> {
    return this.http.put<ApiResponse<CompositionSummary>>(
      `${environment.apiUrl}/instruments/${instrumentId}/composition`,
      payload
    );
  }

  deleteCurrent(instrumentId: number): Observable<ApiResponse<void>> {
    return this.http.delete<ApiResponse<void>>(
      `${environment.apiUrl}/instruments/${instrumentId}/composition`
    );
  }
}
