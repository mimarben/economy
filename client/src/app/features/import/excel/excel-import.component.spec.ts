import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { provideTranslateService } from '@ngx-translate/core';

import { ExcelImportComponent } from './excel-import.component';
import { BankService } from '@finance_services/bank.service';
import { AccountService } from '@finance_services/account.service';
import { SourceService } from '@finance_services/source.service';
import { CardService } from '@app/services/cards/cards.service';
import { IncomeCategoryService } from '@incomes_services/income-category.service';
import { ExpenseCategoryService } from '@app/services/expenses/expense-category.service';
import { RuleCategorizerService } from '@import_services/rule-categorizer.service';
import { ExcelParserService } from '@import_services/excel-parser.service';
import { UtilsService } from '@utils/utils.service';
import { ToastService } from '@core_services/toast.service';
import { TransactionImportService } from '@app/services/import/transaction-import.service';
import { ImportProfilesService, ImportOriginsService } from '@import_services/import-profiles.service';
import { AuthService } from '@app/services/auth/auth.service';
import { UserService } from '@app/services/users/user.service';
import { CategoryRuleService } from '@app/services/rules/category-rule.service';
import { InvestmentService } from '@app/services/investments/investment.service';

describe('ExcelImportComponent import exclusions', () => {
  let fixture: ComponentFixture<ExcelImportComponent>;
  let importAtomic: jasmine.Spy;
  let warning: jasmine.Spy;

  beforeEach(() => {
    importAtomic = jasmine.createSpy('importAtomic')
      .and.returnValue(of({ response: { inserted: 1, duplicates: 0 } }));
    warning = jasmine.createSpy('warning');

    TestBed.configureTestingModule({
      imports: [ExcelImportComponent],
      providers: [
        provideTranslateService(),
        { provide: BankService, useValue: {} },
        { provide: AccountService, useValue: {} },
        { provide: SourceService, useValue: {} },
        { provide: CardService, useValue: {} },
        { provide: IncomeCategoryService, useValue: {} },
        { provide: ExpenseCategoryService, useValue: {} },
        { provide: RuleCategorizerService, useValue: {} },
        { provide: ExcelParserService, useValue: {} },
        { provide: UtilsService, useValue: {} },
        { provide: ToastService, useValue: { warning, success: jasmine.createSpy('success') } },
        { provide: TransactionImportService, useValue: { importAtomic } },
        { provide: ImportOriginsService, useValue: {} },
        { provide: ImportProfilesService, useValue: {} },
        { provide: AuthService, useValue: {} },
        { provide: UserService, useValue: {} },
        { provide: CategoryRuleService, useValue: {} },
        { provide: InvestmentService, useValue: {} },
      ],
    });
    fixture = TestBed.createComponent(ExcelImportComponent);
  });

  it('does not validate or import a discarded transfer row', () => {
    const component = fixture.componentInstance;
    component.transactions = [
      {
        date: 'not-a-date',
        description: 'Discarded invalid transfer',
        amount: Number.NaN,
        selected: false,
        ignore_in_analysis: true,
        transfer_direction: 'out',
        account_id: null,
        transfer_counterparty_account_id: null,
      },
      {
        date: '2026-01-01',
        description: 'Importable transfer',
        amount: -10,
        selected: false,
        ignore_in_analysis: false,
        transfer_direction: 'out',
        account_id: 1,
        transfer_counterparty_account_id: 2,
      },
    ];

    component.confirmImport();

    expect(warning).not.toHaveBeenCalled();
    expect(importAtomic).toHaveBeenCalledOnceWith({
      expenses: [jasmine.objectContaining({ name: 'Importable transfer' })],
      incomes: [],
    });
  });

  it('requires sources on categorized transactions before importing', () => {
    const component = fixture.componentInstance;
    component.transactions = [
      {
        date: '2026-01-01',
        description: 'Expense without source',
        amount: -10,
        selected: true,
        suggestedCategoryId: 1,
        source_id: null,
      },
    ];

    component.confirmImport();

    expect(warning).toHaveBeenCalledWith('excel_import.source_required', { count: 1 });
    expect(importAtomic).not.toHaveBeenCalled();
  });
});
