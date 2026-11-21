import { HttpClient } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ApiResponse } from '@app/models/core/APIResponse';
import { environment } from '@env/environment';
import {
  CompositionSummary,
  CompositionUpsert,
  InvestmentComposition
} from '@investments_models/InstrumentComposition';

@Injectable({ providedIn: 'root' })
export class InstrumentCompositionService {
  constructor(private http: HttpClient) {}

  getCurrent(investmentId: number): Observable<ApiResponse<InvestmentComposition[]>> {
    return this.http.get<ApiResponse<InvestmentComposition[]>>(
      `${environment.apiUrl}/investments/${investmentId}/composition`
    );
  }

  getHistory(investmentId: number): Observable<ApiResponse<InvestmentComposition[]>> {
    return this.http.get<ApiResponse<InvestmentComposition[]>>(
      `${environment.apiUrl}/investments/${investmentId}/composition/history`
    );
  }

  replace(
    investmentId: number,
    payload: CompositionUpsert
  ): Observable<ApiResponse<CompositionSummary>> {
    return this.http.put<ApiResponse<CompositionSummary>>(
      `${environment.apiUrl}/investments/${investmentId}/composition`,
      payload
    );
  }

  deleteCurrent(investmentId: number): Observable<ApiResponse<void>> {
    return this.http.delete<ApiResponse<void>>(
      `${environment.apiUrl}/investments/${investmentId}/composition`
    );
  }
}
