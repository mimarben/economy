/**
 * Instrument Service - Extends BaseCrudService following ISP pattern
 * CRUD for the local instrument catalogue (funds, ETFs, managed portfolios).
 */
import { Injectable } from '@angular/core';
import { BaseCrudService } from '@core_services/base-crud.service';
import { HttpClient } from '@angular/common/http';
import { Instrument } from '@investments_models/Instrument';

@Injectable({
  providedIn: 'root'
})
export class InstrumentService extends BaseCrudService<Instrument> {
  constructor(protected override http: HttpClient) {
    super(http, 'instruments');
  }
}
