/**
 * Market Quote Service - quotes cache, search and price history.
 * Positions have their own
 * PositionService. Not a CRUD entity, so it does not extend BaseCrudService.
 */

import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '@env/environment';
import { ApiResponse } from '@app/models/core/APIResponse';
import {
  InvestmentHistoryResponse,
  MarketDailyClose,
  MarketHistoryPoint,
  MarketQuote,
  SearchResponse
} from '@investments_models/MarketQuotes';

@Injectable({
  providedIn: 'root'
})
export class MarketQuoteService {
  constructor(protected http: HttpClient) {}

  /** Quotes for arbitrary ISINs. */
  getQuotes(isins: string[], forceRefresh = false): Observable<ApiResponse<MarketQuote[]>> {
    let params = new HttpParams().set('isins', isins.join(','));
    if (forceRefresh) {
      params = params.set('refresh', 'true');
    }
    return this.http.get<ApiResponse<MarketQuote[]>>(
      `${environment.apiUrl}/market/quotes`,
      { params }
    );
  }

  /**
   * Búsqueda universal contra /market/search del backend.
   * Selecciona obligatoriamente cuando hay varios resultados.
   */
  searchInstruments(query: string, limit: number = 20): Observable<ApiResponse<SearchResponse>> {
    const params = new HttpParams()
      .set('q', query)
      .set('limit', limit.toString());
    return this.http.get<ApiResponse<SearchResponse>>(
      `${environment.apiUrl}/market/search`,
      { params }
    );
  }

  /** Fetch a fresh quote for one instrument (uses the market data provider). */
  syncInstrument(instrumentId: number): Observable<ApiResponse<MarketQuote>> {
    return this.http.post<ApiResponse<MarketQuote>>(
      `${environment.apiUrl}/market/instruments/${instrumentId}/sync`,
      {}
    );
  }

  /** Fetch a fresh quote for every active instrument (uses the provider). */
  syncAll(): Observable<ApiResponse<MarketQuote[]>> {
    return this.http.post<ApiResponse<MarketQuote[]>>(
      `${environment.apiUrl}/market/sync?refresh=true`,
      {}
    );
  }

  /** Value and money contributed over time of one position. */
  getInvestmentHistory(
    investmentId: number,
    start?: string,
    end?: string,
  ): Observable<ApiResponse<InvestmentHistoryResponse>> {
    let params = new HttpParams();
    if (start) params = params.set('start', start);
    if (end) params = params.set('end', end);
    return this.http.get<ApiResponse<InvestmentHistoryResponse>>(
      `${environment.apiUrl}/investments/${investmentId}/history`,
      { params }
    );
  }

  getInstrumentHistory(
    instrumentId: number,
    start: string,
    end: string,
    refresh = false
  ): Observable<ApiResponse<MarketHistoryPoint[]>> {
    let params = new HttpParams().set('start', start).set('end', end);
    if (refresh) params = params.set('refresh', 'true');
    return this.http.get<ApiResponse<MarketHistoryPoint[]>>(
      `${environment.apiUrl}/market/instruments/${instrumentId}/history`,
      { params }
    );
  }

  getDailyCloses(
    instrumentId: number, start: string, end: string, refresh = false,
  ): Observable<ApiResponse<MarketDailyClose[]>> {
    const params = new HttpParams().set('start', start).set('end', end);
    const url = `${environment.apiUrl}/market/instruments/${instrumentId}/daily-closes`;
    return refresh
      ? this.http.post<ApiResponse<MarketDailyClose[]>>(`${url}/sync`, null, { params })
      : this.http.get<ApiResponse<MarketDailyClose[]>>(url, { params });
  }

  /** Sync a single investment's valuation (creates a 'hold' log entry). */
  syncInvestmentValuation(investmentId: number): Observable<ApiResponse<unknown>> {
    return this.http.post<ApiResponse<unknown>>(
      `${environment.apiUrl}/investments/${investmentId}/sync-valuation`,
      {}
    );
  }
}
