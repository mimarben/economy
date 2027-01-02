import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideTranslateService } from '@ngx-translate/core';
import { SearchableSelectComponent } from './searchable-select.component';

describe(SearchableSelectComponent.name, () => {
  let fixture: ComponentFixture<SearchableSelectComponent>;
  let component: SearchableSelectComponent;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [SearchableSelectComponent],
      providers: [provideTranslateService()],
    }).compileComponents();
    fixture = TestBed.createComponent(SearchableSelectComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('options', [
      { id: 1, name: 'Cuenta 10', bank: { name: 'Banco Azul' } },
      { id: 2, name: 'Cuenta 2', bank: { name: 'Banco Naranja' } },
      { id: 3, name: 'Ñandú', bank: { name: 'Caja Verde' } },
    ]);
    fixture.detectChanges();
  });

  it('filters by substring, ignoring accents and searching nested option fields', () => {
    component.onInput('azul');
    expect(component.filteredOptions()).toEqual([
      { id: 1, name: 'Cuenta 10', bank: { name: 'Banco Azul' } },
    ]);

    component.onInput('nandu');
    expect(component.filteredOptions()[0]).toEqual({
      id: 3,
      name: 'Ñandú',
      bank: { name: 'Caja Verde' },
    });
  });

  it('uses Spanish natural ordering and emits bound values for single and multiple choices', () => {
    expect(component.sortedOptions().map(option => component.optionLabel(option)))
      .toEqual(['Cuenta 2', 'Cuenta 10', 'Ñandú']);

    component.choose(component.options()[1]);
    expect(component.valor()).toBe(2);

    fixture.componentRef.setInput('multiple', true);
    component.choose(component.options()[0]);
    expect(component.valor()).toEqual([1]);
    component.choose(component.options()[0]);
    expect(component.valor()).toEqual([]);
  });

  it('replaces an existing single selection with one choice', () => {
    component.valor.set(1);

    component.choose(component.options()[1]);

    expect(component.valor()).toBe(2);
    expect(component.query()).toBe('');
    expect(component.optionLabel(component.selectedOptions()[0])).toBe('Cuenta 2');
  });

  it('commits a search result and displays later parent value changes without clearing first', () => {
    component.valor.set(1);
    component.onInput('nandu');
    component.choose(component.filteredOptions()[0]);

    expect(component.valor()).toBe(3);
    expect(component.query()).toBe('');

    component.valor.set(2);
    fixture.detectChanges();

    const input = fixture.nativeElement.querySelector('input') as HTMLInputElement;
    expect(input.value).toBe('Cuenta 2');
  });

  it('selects the current value when the panel opens so typing can replace it', () => {
    fixture.componentRef.setInput('options', [{ id: 7, name: 'MyInvestor' }]);
    component.valor.set(7);
    fixture.detectChanges();

    const input = fixture.nativeElement.querySelector('input') as HTMLInputElement;
    component.onPanelOpened();

    expect(component.panelOpen()).toBeTrue();
    expect(input.selectionStart).toBe(0);
    expect(input.selectionEnd).toBe('MyInvestor'.length);
  });
});
