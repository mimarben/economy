import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideTranslateService } from '@ngx-translate/core';
import { of } from 'rxjs';
import { IncomeAnalysisComponent } from './income-analysis.component';
import { IncomeService } from '@incomes_services/income.service';
import { IncomeCategoryService } from '@incomes_services/income-category.service';
import { SourceService } from '@finance_services/source.service';
import { AccountService } from '@finance_services/account.service';

describe('IncomeAnalysisComponent chart', () => {
  let component: IncomeAnalysisComponent;
  let fixture: ComponentFixture<IncomeAnalysisComponent>;

  beforeEach(() => {
    const date = `${new Date().getFullYear()}-01-01`;
    TestBed.configureTestingModule({
      imports: [IncomeAnalysisComponent],
      providers: [
        provideTranslateService(),
        provideRouter([]),
        { provide: IncomeService, useValue: { getAllForAnalysis: () => of([
          { date, currency: 'EUR', account_id: 1, source_id: 1, category_id: 1, amount: 100 },
          { date, currency: 'EUR', account_id: 2, source_id: 2, category_id: 1, amount: 200 },
          { date, currency: 'USD', account_id: 1, source_id: 1, category_id: 1, amount: 30 },
          { date: `${new Date().getFullYear() - 1}-12-01`, currency: 'EUR', account_id: 1, source_id: 1, category_id: 1, amount: 75 },
          { date: `${new Date().getFullYear() + 1}-01-01`, currency: 'EUR', account_id: 1, source_id: 1, category_id: 1, amount: 99 },
        ]) } },
        { provide: IncomeCategoryService, useValue: { getAll: () => of({ response: [{ id: 1, name: 'Income' }] }) } },
        { provide: SourceService, useValue: { getAll: () => of({ response: [
          { id: 1, name: 'AVL' }, { id: 2, name: 'PYSCO' },
        ] }) } },
        { provide: AccountService, useValue: { getAll: () => of({ response: [
          { id: 1, name: 'Account A', users: [{ name: 'Owner A' }] },
          { id: 2, name: 'Account B', users: [{ name: 'Owner B' }] },
        ] }) } },
      ],
    });
    fixture = TestBed.createComponent(IncomeAnalysisComponent);
    component = fixture.componentInstance;
    component.ngOnInit();
  });

  it('stacks separate account and source series without mixing currencies', () => {
    const charts = component.chartsByCurrency();
    const euros = charts.find(chart => chart.currency === 'EUR')!;
    expect(euros.data.datasets.map(dataset => dataset.label)).toEqual([
      'Owner A · Account A · AVL', 'Owner B · Account B · PYSCO',
    ]);
    expect(euros.data.datasets.map(dataset => dataset.data[0])).toEqual([100, 200]);
    expect(charts.find(chart => chart.currency === 'USD')!.data.datasets[0].data[0]).toBe(30);
    expect(euros.data.labels?.length).toBe(component.today.getMonth() + 1);
    expect(component.chartOptions.scales?.['x']?.stacked).toBeTrue();
    expect(component.chartOptions.scales?.['y']?.stacked).toBeTrue();
  });

  it('filters only the chart when an account is selected', () => {
    component.selectedAccount.set(2);
    const charts = component.chartsByCurrency();
    expect(charts.length).toBe(1);
    expect(charts[0].data.datasets[0].label).toBe('Owner B · Account B · PYSCO');
    expect(charts[0].data.datasets[0].data[0]).toBe(200);
    expect(component.currencyTotals().find(total => total.currency === 'EUR')?.total).toBe(300);
  });

  it('offers historical years with data and shows all twelve months for a past year', () => {
    const previousYear = component.year - 1;
    expect(component.chartYears()).toEqual([component.year, previousYear]);
    component.selectedChartYear.set(previousYear);
    const chart = component.chartsByCurrency()[0];
    expect(chart.data.labels?.length).toBe(12);
    expect(chart.data.datasets[0].data[11]).toBe(75);
    expect(component.currencyTotals().find(total => total.currency === 'EUR')?.total).toBe(300);
    component.selectedAccount.set(2);
    expect(component.chartsByCurrency()).toEqual([]);
    component.selectedAccount.set(1);
    expect(component.chartsByCurrency()[0].data.datasets[0].data[11]).toBe(75);
  });

  it('allows the current year with no income while retaining historical years', () => {
    component.chartIncomes.update(incomes => incomes.filter(income => income.date.startsWith(`${component.year - 1}-`)));
    component.currencyTotals.set([]);
    spyOn(component, 'loadData');
    fixture.detectChanges();
    expect(component.chartYears()).toEqual([component.year, component.year - 1]);
    expect(component.chartsByCurrency()).toEqual([]);
    expect(fixture.nativeElement.querySelectorAll('mat-select').length).toBe(2);
    component.selectedChartYear.set(component.year - 1);
    expect(component.chartsByCurrency()[0].data.datasets[0].data[11]).toBe(75);
  });
});
