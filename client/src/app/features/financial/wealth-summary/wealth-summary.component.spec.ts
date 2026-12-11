import { TestBed } from '@angular/core/testing';
import { NEVER } from 'rxjs';
import { TranslateService } from '@ngx-translate/core';
import {
  SummaryService,
  WealthAccount,
  WealthSummaryResponse,
} from '@app/services/summary.service';
import { WealthSummaryComponent } from './wealth-summary.component';

function account(
  accountId: number,
  cash: number | null,
  ownerIds: number[],
  ownerNames: string[],
): WealthAccount {
  return {
    account_id: accountId,
    account_name: `Account ${accountId}`,
    currency: 'EUR',
    owners: ownerNames.join(' + '),
    owner_ids: ownerIds,
    owner_names: ownerNames,
    cash,
    cash_reconciled: cash !== null,
    deposits: 0,
    investments: 0,
    known_capital: cash ?? 0,
    investment_items: 0,
    unvalued_positions: 0,
    wealth_type: 'bank',
  };
}

describe('WealthSummaryComponent', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [WealthSummaryComponent],
      providers: [
        {
          provide: SummaryService,
          useValue: { getWealthSummary: () => NEVER },
        },
        {
          provide: TranslateService,
          useValue: {
            onLangChange: NEVER,
            getCurrentLang: () => 'es',
            instant: (key: string) => key,
          },
        },
      ],
    }).compileComponents();
  });

  it('splits shared-account cash evenly and excludes accounts without reconciled cash', () => {
    const fixture = TestBed.createComponent(WealthSummaryComponent);
    const component = fixture.componentInstance;
    const accounts = [
      account(1, 100.01, [1, 2], ['Miguel Martín', 'Silvia Martín']),
      account(2, 40, [1], ['Miguel Martín']),
      account(3, null, [2], ['Silvia Martín']),
    ];

    component.summary.set({
      generated_at: '2026-12-11T00:00:00',
      currency: 'EUR',
      totals: {
        cash: 140.01,
        deposits: 0,
        investments: 0,
        known_capital: 140.01,
        investment_items: 0,
        unreconciled_accounts: 1,
        unvalued_positions: 0,
      },
      owners: [],
      accounts,
    } satisfies WealthSummaryResponse);

    expect(component.holderBalances()).toEqual([
      { key: '1', name: 'Miguel Martín', cash: 90.01 },
      { key: '2', name: 'Silvia Martín', cash: 50 },
    ]);
    expect(component.cashTotal()).toBe(140.01);
    expect(component.cashAccounts().map(row => row.account_id)).toEqual([1, 2]);
  });
});
