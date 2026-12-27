import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { ApiResponse } from '@app/models/core/APIResponse';
import { environment } from '@env/environment';

export interface ApiTokenCreated {
  id: number;
  name: string;
  prefix: string;
  scopes: string[];
  expires_at: string | null;
  token: string;
  created_at: string;
}

export interface ApiTokenSummary {
  id: number;
  name: string;
  prefix: string;
  scopes: string[];
  expires_at: string | null;
  revoked_at: string | null;
  last_used_at: string | null;
  created_at: string;
  status: 'active' | 'expired' | 'revoked';
}

export interface ApiTokenCreateRequest {
  name: string;
  scopes: string[];
  expires_in_days: number | null;
}

@Injectable({ providedIn: 'root' })
export class ApiTokenService {
  private readonly baseUrl = `${environment.apiUrl}/me/tokens`;

  constructor(private http: HttpClient) {}

  create(payload: ApiTokenCreateRequest): Observable<ApiResponse<ApiTokenCreated>> {
    return this.http.post<ApiResponse<ApiTokenCreated>>(this.baseUrl, payload);
  }

  list(): Observable<ApiResponse<ApiTokenSummary[]>> {
    return this.http.get<ApiResponse<ApiTokenSummary[]>>(this.baseUrl);
  }

  revoke(id: number): Observable<ApiResponse<void>> {
    return this.http.delete<ApiResponse<void>>(`${this.baseUrl}/${id}`);
  }
}