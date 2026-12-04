import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MATERIAL_ANIMATIONS } from '@angular/material/core';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { provideTranslateService } from '@ngx-translate/core';

import { InvestmentInstrumentDialogComponent } from './investment-instrument-dialog.component';

describe('InvestmentInstrumentDialogComponent', () => {
  let fixture: ComponentFixture<InvestmentInstrumentDialogComponent>;
  let dialogRef: jasmine.SpyObj<MatDialogRef<InvestmentInstrumentDialogComponent>>;

  beforeEach(async () => {
    dialogRef = jasmine.createSpyObj('MatDialogRef', ['close']);
    await TestBed.configureTestingModule({
      imports: [InvestmentInstrumentDialogComponent],
      providers: [
        provideTranslateService(),
        { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
        { provide: MatDialogRef, useValue: dialogRef },
        {
          provide: MAT_DIALOG_DATA,
          useValue: {
            title: 'dialogs.new_investment_instrument',
            action: 'investments_instrument.add',
            instruments: [
              { id: 1, name: 'Global Equity ETF', isin: 'IE0000000001', asset_class: 'ETF', currency: 'EUR' },
              { id: 2, name: 'European Bond Fund', isin: 'LU0000000002', asset_class: 'FUND', currency: 'EUR' },
            ],
            selectedInstrumentId: null,
          },
        },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(InvestmentInstrumentDialogComponent);
    fixture.detectChanges();
  });

  it('filters the catalog by name or ISIN', () => {
    const component = fixture.componentInstance;

    component.query.set('equity');
    expect(component.filteredInstruments().map(instrument => instrument.id)).toEqual([1]);

    component.query.set('LU0000000002');
    expect(component.filteredInstruments().map(instrument => instrument.id)).toEqual([2]);
  });

  it('closes with the selected instrument id', () => {
    fixture.componentInstance.select(2);

    fixture.componentInstance.save(new Event('submit'));

    expect(dialogRef.close).toHaveBeenCalledOnceWith({ instrument_id: 2 });
  });
});
