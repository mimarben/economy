import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '@env/environment';
import { ApiResponse } from '@app/models/core/APIResponse';

export interface TotalByCategory {
  category_id: number;
  category_name: string;
  type: 'expense' | 'income' | 'investment';
  total: number;
}

export interface TotalBySource {
  source_id: number;
  source_name: string;
  type: 'expense' | 'income';
  total: number;
}

export interface TotalByUser {
  user_id: number;
  user_name: string;
  total: number;
}

export interface TotalOverTime {
  date: string;
  expense: number;
  income: number;
  investment: number;
  net: number;
}

export interface IncomeVsExpense {
  total_income: number;
  total_expense: number;
  net: number;
  count_transactions: number;
}

export interface SummaryResponse {
  period_start: string;
  period_end: string;
  totals_by_category: TotalByCategory[];
  totals_by_source: TotalBySource[];
  totals_by_user: TotalByUser[];
  totals_over_time: TotalOverTime[];
  income_vs_expense: IncomeVsExpense;
}

export interface WealthTotals {
  cash: number;
  deposits: number;
  investments: number;
  known_capital: number;
  investment_items: number;
  unreconciled_accounts: number;
  unvalued_positions: number;
}

export interface WealthOwner {
  owner_key: string;
  owner_name: string;
  account_count: number;
  cash: number;
  deposits: number;
  investments: number;
  known_capital: number;
  investment_items: number;
  unreconciled_accounts: number;
  unvalued_positions: number;
}

export interface WealthAccount {
  account_id: number;
  account_name: string;
  currency: string;
  owners: string;
  owner_ids?: number[];
  owner_names?: string[];
  cash: number | null;
  cash_reconciled: boolean;
  deposits: number;
  investments: number;
  known_capital: number;
  investment_items: number;
  unvalued_positions: number;
  wealth_type: 'bank' | 'investment' | 'mixed';
}

export interface WealthSummaryResponse {
  generated_at: string;
  currency: string;
  totals: WealthTotals;
  owners: WealthOwner[];
  accounts: WealthAccount[];
}

export type PeriodType = 'today' | 'week' | 'month' | 'year' | 'custom';

@Injectable({
  providedIn: 'root'
})
export class SummaryService {
  private readonly apiUrl = `${environment.apiUrl}/summary`;

  constructor(private http: HttpClient) {}

  /**
   * Get summary for a custom date range.
   */
  getSummary(startDate: string, endDate: string): Observable<ApiResponse<SummaryResponse>> {
    let params = new HttpParams()
      .set('start_date', startDate)
      .set('end_date', endDate);

    return this.http.get<ApiResponse<SummaryResponse>>(this.apiUrl, { params });
  }

  /**
   * Get summary for today.
   */
  getTodaySummary(): Observable<ApiResponse<SummaryResponse>> {
    return this.http.get<ApiResponse<SummaryResponse>>(`${this.apiUrl}/today`);
  }

  /**
   * Get summary for current week.
   */
  getWeekSummary(): Observable<ApiResponse<SummaryResponse>> {
    return this.http.get<ApiResponse<SummaryResponse>>(`${this.apiUrl}/week`);
  }

  /**
   * Get summary for current month.
   */
  getMonthSummary(): Observable<ApiResponse<SummaryResponse>> {
    return this.http.get<ApiResponse<SummaryResponse>>(`${this.apiUrl}/month`);
  }

  /**
   * Get summary for current year.
   */
  getYearSummary(): Observable<ApiResponse<SummaryResponse>> {
    return this.http.get<ApiResponse<SummaryResponse>>(`${this.apiUrl}/year`);
  }

  getWealthSummary(): Observable<ApiResponse<WealthSummaryResponse>> {
    return this.http.get<ApiResponse<WealthSummaryResponse>>(
      `${this.apiUrl}/wealth`,
    );
  }
}
