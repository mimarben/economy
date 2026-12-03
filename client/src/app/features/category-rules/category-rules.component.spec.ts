import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MATERIAL_ANIMATIONS, provideNativeDateAdapter } from '@angular/material/core';
import { provideTranslateService } from '@ngx-translate/core';
import { of, Subject } from 'rxjs';

import { CategoryRuleService } from '@app/services/rules/category-rule.service';
import { ExpenseCategoryService } from '@services/expenses/expense-category.service';
import { IncomeCategoryService } from '@services/incomes/income-category.service';
import { InvestmentCategoryService } from '@services/investments/investment-category.service';
import { CategoryRulesComponent } from './category-rules.component';

describe('CategoryRulesComponent', () => {
  let fixture: ComponentFixture<CategoryRulesComponent>;
  let incomeCategories: Subject<{ response: { id: number; name: string }[] }>;

  beforeEach(() => {
    incomeCategories = new Subject();
    TestBed.configureTestingModule({
      imports: [CategoryRulesComponent],
      providers: [
        provideTranslateService(),
        ...provideNativeDateAdapter(),
        { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
        {
          provide: CategoryRuleService,
          useValue: {
            getAllRules: () => of([{
              name: 'Ocio', pattern: 'copas', type: 'income', category_id: 14,
              priority: 100, is_active: true,
            }]),
          },
        },
        { provide: ExpenseCategoryService, useValue: { getAll: () => of({ response: [] }) } },
        { provide: IncomeCategoryService, useValue: { getAll: () => incomeCategories } },
        { provide: InvestmentCategoryService, useValue: { getAll: () => of({ response: [] }) } },
      ],
    });
    fixture = TestBed.createComponent(CategoryRulesComponent);
    fixture.detectChanges();
  });

  it('updates category labels when categories load after the rules', () => {
    const categoryCell = (): HTMLElement =>
      fixture.nativeElement.querySelector('td.mat-column-category_id');
    expect(categoryCell().textContent).toContain('#14');

    incomeCategories.next({ response: [{ id: 14, name: 'Ocio' }] });
    fixture.detectChanges();

    expect(categoryCell().textContent).toContain('Ocio');
  });
});
