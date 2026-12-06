import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { ApiResponse } from '@app/models/core/APIResponse';
import { BaseCrudService } from '@core_services/base-crud.service';

export interface Transfer {
  id?: number;
  date: string;
  amount: number;
  description?: string | null;
  from_account_id: number;
  to_account_id: number;
}

@Injectable({
  providedIn: 'root'
})
export class TransferService extends BaseCrudService<Transfer> {
  constructor(protected override http: HttpClient) {
    super(http, 'transfers');
  }
}