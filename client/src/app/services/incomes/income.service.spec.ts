import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { IncomeService } from './income.service';

describe('IncomeService analysis pagination', () => {
  let service: IncomeService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting(), IncomeService],
    });
    service = TestBed.inject(IncomeService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('loads older pages until the last partial page', () => {
    let count = 0;
    service.getAllForAnalysis().subscribe(incomes => count = incomes.length);
    const first = http.expectOne(request => request.url.endsWith('/incomes') && request.params.get('page') === '1');
    expect(first.request.params.get('per_page')).toBe('1000');
    first.flush({ response: Array.from({ length: 1000 }, (_, id) => ({ id })) });
    http.expectOne(request => request.url.endsWith('/incomes') && request.params.get('page') === '2')
      .flush({ response: [{ id: 1000 }] });
    expect(count).toBe(1001);
  });

  it('reports an error if a later page fails', () => {
    let failed = false;
    service.getAllForAnalysis().subscribe({ error: () => failed = true });
    http.expectOne(request => request.params.get('page') === '1')
      .flush({ response: Array.from({ length: 1000 }, (_, id) => ({ id })) });
    http.expectOne(request => request.params.get('page') === '2')
      .flush('error', { status: 500, statusText: 'Server Error' });
    expect(failed).toBeTrue();
  });
});
