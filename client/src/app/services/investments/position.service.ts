/**
 * Position Service - read-only access to the positions endpoints.
 * A position is an investment with its movements added up and valued.
 * Not a CRUD entity (movements and positions have their own services), so
 * it does not extend BaseCrudService.
 */

import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '@env/environment';
import { ApiResponse } from '@app/models/core/APIResponse';
import { PositionDetail, PositionList } from '@investments_models/Position';

@Injectable({
  providedIn: 'root'
})
export class PositionService {
  constructor(private http: HttpClient) {}

  /** Every position of the user's accounts. Never calls the market data
   *  provider unless `refresh` is true (the user pressing "update"). */
  list(refresh = false): Observable<ApiResponse<PositionList>> {
    const params = refresh ? new HttpParams().set('refresh', 'true') : undefined;
    return this.http.get<ApiResponse<PositionList>>(
      `${environment.apiUrl}/positions`,
      { params }
    );
  }

  /** One position with its movements. */
  get(investmentId: number, refresh = false): Observable<ApiResponse<PositionDetail>> {
    const params = refresh ? new HttpParams().set('refresh', 'true') : undefined;
    return this.http.get<ApiResponse<PositionDetail>>(
      `${environment.apiUrl}/positions/${investmentId}`,
      { params }
    );
  }

}
