import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { environment } from '@env/environment';
import { ApiResponse } from '@app/models/core/APIResponse';
import { InvestmentInstrument } from '@investments_models/InvestmentInstrument';

@Injectable({ providedIn: 'root' })
export class InvestmentInstrumentService {
  private readonly baseUrl = environment.apiUrl;

  constructor(private http: HttpClient) {}

  getByInvestment(investmentId: number) {
    return this.http.get<any>(`${this.baseUrl}/investments/${investmentId}/instruments`);
  }

  getByInvestments(investmentIds: number[]) {
    let params = new HttpParams();
    investmentIds.forEach(id => {
      params = params.append('investment_ids', id);
    });
    return this.http.get<ApiResponse<Record<string, InvestmentInstrument[]>>>(
      `${this.baseUrl}/investments/instruments`,
      { params },
    );
  }

  create(investmentId: number, data: Partial<InvestmentInstrument>) {
    return this.http.post<any>(`${this.baseUrl}/investments/${investmentId}/instruments`, data);
  }

  update(id: number, data: Partial<InvestmentInstrument>) {
    return this.http.patch<any>(`${this.baseUrl}/investment-instruments/${id}`, data);
  }

  delete(id: number) {
    return this.http.delete<any>(`${this.baseUrl}/investment-instruments/${id}`);
  }
}