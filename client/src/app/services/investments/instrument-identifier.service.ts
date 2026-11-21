/**
 * Instrument Identifier Service - CRUD for ISIN/ticker identifiers.
 * This is how ISINs get assigned to the funds of a portfolio.
 */
import { Injectable } from '@angular/core';
import { BaseCrudService } from '@core_services/base-crud.service';
import { HttpClient } from '@angular/common/http';
import { InstrumentIdentifier } from '@investments_models/InstrumentIdentifier';

@Injectable({
  providedIn: 'root'
})
export class InstrumentIdentifierService extends BaseCrudService<InstrumentIdentifier> {
  constructor(protected override http: HttpClient) {
    super(http, 'instrument_identifiers');
  }
}
