import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MATERIAL_ANIMATIONS, provideNativeDateAdapter } from '@angular/material/core';
import { provideTranslateService } from '@ngx-translate/core';

import { GenericFormComponent } from './generic-form.component';
import { FormFieldConfig } from './form-config';

describe(GenericFormComponent.name, () => {
  function createForm(
    fields: FormFieldConfig[],
    initialData?: Record<string, any>,
  ): ComponentFixture<GenericFormComponent> {
    TestBed.configureTestingModule({
      imports: [GenericFormComponent],
      providers: [
        provideTranslateService(), provideNativeDateAdapter(),
        { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
      ],
    });
    const fixture = TestBed.createComponent(GenericFormComponent);
    fixture.componentRef.setInput('fields', fields);
    fixture.componentRef.setInput('initialData', initialData);
    fixture.detectChanges();
    return fixture;
  }

  it('uses field defaults when initial data is omitted', () => {
    const defaultDate = new Date(2026, 11, 23);
    const component = createForm([
      { key: 'date', label: 'labels.date', type: 'date', required: true, defaultValue: defaultDate },
    ]).componentInstance;

    expect(component.form.get('date')?.value).toBe(defaultDate);
  });

  it('refreshes conditional validators without re-entering the field onChange', () => {
    const onChange = jasmine.createSpy('onChange');
    const component = createForm([
      { key: 'action', label: 'fields.action', type: 'select', options: [{ value: 'hold', label: 'hold' }] },
      { key: 'amount', label: 'fields.amount', type: 'number', onChange, requiredWhen: () => true },
    ]).componentInstance;

    component.form.get('amount')?.setValue(10);

    expect(onChange).toHaveBeenCalledTimes(1);
  });

  it('keeps the form validity in sync with a conditional validator', async () => {
    const component = createForm([
      { key: 'action', label: 'fields.action', type: 'select', options: [{ value: 'hold', label: 'hold' }] },
      { key: 'amount', label: 'fields.amount', type: 'number', requiredWhen: form => form.get('action')?.value === 'hold' },
    ]).componentInstance;
    const validity: boolean[] = [];
    component.formValidity.subscribe((valid: boolean) => validity.push(valid));

    component.form.get('action')?.setValue('hold');
    await Promise.resolve();
    expect(validity.at(-1)).toBeFalse();

    component.form.get('amount')?.setValue(10);
    await Promise.resolve();
    expect(validity.at(-1)).toBeTrue();
  });
});
