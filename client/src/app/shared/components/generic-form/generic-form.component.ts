import { Component, Input, Output, EventEmitter, OnChanges, SimpleChanges, OnDestroy, ChangeDetectorRef, ViewChildren, QueryList, AfterViewInit } from '@angular/core';
import { FormGroup, FormBuilder, Validators, ValidatorFn } from '@angular/forms';
import { CommonModule } from '@angular/common';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';

import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { FormFieldConfig } from './form-config';
import { UtilsService } from '@app/utils/utils.service';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { SearchableSelectComponent } from '@shared/searchable-select/searchable-select.component';
@Component({
  selector: 'app-generic-form',
  templateUrl: './generic-form.component.html',
  styleUrl: './generic-form.component.css',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    ReactiveFormsModule,
    ...MATERIAL_IMPORTS,
    TranslateModule,
    SearchableSelectComponent,
  ]
})
export class GenericFormComponent implements OnChanges, AfterViewInit, OnDestroy {
  @Input() fields: FormFieldConfig[] = [];
  @Input() initialData: Record<string, any> | undefined = {};
  @Input() twoColumnLayout = false;
  @Input() wide = false;
  @Output() formSubmit = new EventEmitter<Record<string, any>>();
  @Output() formValidity = new EventEmitter<boolean>();
  @Output() formDirty = new EventEmitter<boolean>();
  @ViewChildren('columnKeyInput') columnKeyInputs!: QueryList<any>;
  
  form: FormGroup;
  columnsRows: Array<{ id: number; key: string; aliases: string }> = [];
  private columnRowIdCounter = 0;
  private destroy$ = new Subject<void>();
  private lastAddedRowId: number | null = null;
  private shouldFocusInput = false;

  constructor(
    private fb: FormBuilder,
    private utilsService: UtilsService,
    private cdr: ChangeDetectorRef,
    private translate: TranslateService,
  ) {
    this.form = this.fb.group({});
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  ngAfterViewInit(): void {
    // Suscribirse a cambios en los inputs de columnas para hacer focus cuando se añade una nueva fila
    if (this.columnKeyInputs) {
      this.columnKeyInputs.changes
        .pipe(takeUntil(this.destroy$))
        .subscribe(() => {
          if (this.shouldFocusInput) {
            this.focusOnColumnInput();
          }
        });
    }

    // Hacer focus inicial si es necesario
    if (this.shouldFocusInput) {
      this.focusOnColumnInput();
    }
  }

  private emitFormValidity(): void {
    // Emit initial state after parent ngAfterViewInit has subscribed
    this.notifyValidity();

    this.form.statusChanges.pipe(takeUntil(this.destroy$)).subscribe(() => {
      this.formValidity.emit(this.form.valid);
      this.formDirty.emit(this.form.dirty);
    });
  }

  /** Revisa la validez en un microtask: se llama durante ngOnChanges, cuando el
   * padre ya ha comprobado sus propios bindings. */
  private notifyValidity(): void {
    Promise.resolve().then(() => {
      this.formValidity.emit(this.form.valid);
      this.formDirty.emit(this.form.dirty);
    });
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['fields']?.currentValue !== changes['fields']?.previousValue ||
        changes['initialData']?.currentValue !== changes['initialData']?.previousValue) {
      this.buildForm();
    }
  }

  /**
   * Builds the form based on the provided fields and initial data.
   */
  private buildForm(): void {
    const controls: Record<string, any> = {};
    this.fields
      .filter(field => this.isValidField(field))
      .forEach(field => {
      if (field.key === 'id') {
        controls[field.key] = this.fb.control(
          { value: this.initialData?.['id'], disabled: true }
        );
      } else {
        controls[field.key] = this.createControl(field);
      }
      });

    this.form = this.fb.group(controls);

    this.fields.forEach((field) => {
      const control = this.form.get(field.key);
      if (!control || !field.onChange) return;
      control.valueChanges.pipe(takeUntil(this.destroy$)).subscribe((value) => {
        field.onChange?.(value, this.form);
      });
    });

    // Un cambio en cualquier campo puede activar o desactivar validadores
    // condicionales; se refresca después de los onChange de cada campo.
    this.form.valueChanges
      .pipe(takeUntil(this.destroy$))
      .subscribe(() => this.refreshConditionalValidators());

    this.refreshConditionalValidators();
    this.emitFormValidity();
    this.initColumnsRows();
  }

  /**
   * Validates a FormFieldConfig to ensure it has required properties.
   * @param field - The field configuration to validate.
   * @returns True if the field is valid, false otherwise.
   */
  private isValidField(field: FormFieldConfig): boolean {
    if (!field?.key || !field?.label || !field?.type) {
      console.warn(`Invalid field configuration: ${JSON.stringify(field)}`);
      return false;
    }
    if (field.type === 'select' && (!field.options || !Array.isArray(field.options))) {
      console.warn(`Select field ${field.key} requires valid options array`);
      return false;
    }
    return true;
  }

  /**
   * Creates a form control for a field with its validators and initial value.
   * @param field - The field configuration.
   * @returns The form control configuration.
   */
  private createControl(field: FormFieldConfig): any[] {
    const validators = this.getValidators(field);
    const initialValue = this.getInitialValue(field);
    return [initialValue, validators];
  }

  /**
   * Retrieves the initial value for a field.
   * @param field - The field configuration.
   * @returns The initial value for the field.
   */
  private getInitialValue(field: FormFieldConfig): any {
    const rawValue = this.initialData?.[field.key];
    const value = (rawValue !== null && rawValue !== undefined)
      ? rawValue
      : (field.defaultValue ?? null);

    if (field.type === 'date') {
      if (typeof value === 'string' && value) {
        return this.utilsService.formatDateShort(value);
      } else if (value instanceof Date) {
        return value;
      }
      return null;
    } else if (field.type === 'number') {
      return value ?? null;
    } else if (field.type === 'checkbox') {
      return value ?? false;
    } else if (field.type === 'select' && field.multiple) {
      if (Array.isArray(value)) {
        return value;
      }
      return value != null && value !== '' ? [value] : [];
    } else if (field.type === 'select') {
      return value != null && value !== '' ? value : null;
    }
    return value ?? '';
  }

  /**
   * Builds the list of validators for a field based on its configuration.
   * @param field - The field configuration.
   * @returns An array of ValidatorFn.
   */
  private getValidators(field: FormFieldConfig): ValidatorFn[] {
    const validators: ValidatorFn[] = field.validators ? [...field.validators] : [];

    if (field.required) {
      if (field.type === 'select' && field.multiple) {
        validators.push((control) => (Array.isArray(control.value) && control.value.length >= 1 ? null : { required: true }));
      } else {
        validators.push(Validators.required);
      }
    }
    if (field.requiredWhen) {
      validators.push((control) => {
        const parent = control.parent as FormGroup | null;
        return parent && field.requiredWhen?.(parent) ? Validators.required(control) : null;
      });
    }

    if (field.type === 'text' || field.type === 'email') {
      if (field.minLength) validators.push(Validators.minLength(field.minLength));
      if (field.maxLength) validators.push(Validators.maxLength(field.maxLength));
      if (field.pattern) validators.push(Validators.pattern(field.pattern));
      if (field.type === 'email') validators.push(Validators.email);
    } else if (field.type === 'number') {
      if (field.min !== undefined) validators.push(Validators.min(field.min));
      if (field.max !== undefined) validators.push(Validators.max(field.max));
    }

    return validators;
  }

  isFieldRequired(field: FormFieldConfig): boolean {
    return Boolean(field.required || field.requiredWhen?.(this.form));
  }

  isFieldVisible(field: FormFieldConfig): boolean {
    return field.visibleWhen?.(this.form) ?? true;
  }

  /**
   * Aplica los validadores condicionales. `emitEvent: false` es lo que evita el
   * bucle: `updateValueAndValidity` vuelve a emitir `valueChanges` (el propio y
   * el del grupo) y la suscripción del grupo llama otra vez aquí.
   */
  private refreshConditionalValidators(): void {
    this.fields
      .filter(field => field.requiredWhen)
      .forEach(field => this.form.get(field.key)?.updateValueAndValidity({ emitEvent: false }));
    this.notifyValidity();
  }

  /**
   * Handles form submission, emitting valid data or marking fields as touched.
   */
  submitForm(): void {
    this.syncColumnsControlFromRows();
    if (this.form.valid) {
      this.formSubmit.emit(this.serializeDates(this.form.value));
    } else {
      this.form.markAllAsTouched();
    }
    this.emitFormValidity();
  }

  serializeDates(value: Record<string, any>): Record<string, any> {
    const result = { ...value };
    this.fields.forEach(field => {
      if (field.type === 'date' && result[field.key] instanceof Date) {
        result[field.key] = this.utilsService.formatDateISO(result[field.key]);
      }
      if (field.type === 'select' && !field.multiple && result[field.key] === '') {
        result[field.key] = null;
      }
    });
    return result;
  }

  /**
   * Generates an error message for a field based on its validation state.
   * @param field - The field configuration.
   * @returns The error message or an empty string.
   */
  getErrorMessage(field: FormFieldConfig): string {
    const control = this.form.get(field.key);
    if (!control || !control.errors || !control.touched) return '';

    const errors = control.errors;
    if (errors['required']) return this.translate.instant('api.VALIDATION_REQUIRED');
    if (errors['email']) return this.translate.instant('api.VALIDATION_INVALID_EMAIL');
    if (errors['minlength']) return this.translate.instant('validation.min_length', { limit: field.minLength });
    if (errors['maxlength']) return this.translate.instant('validation.max_length', { limit: field.maxLength });
    if (errors['pattern']) return this.translate.instant('validation.format');
    if (errors['min']) return this.translate.instant('validation.min_value', { limit: field.min });
    if (errors['max']) return this.translate.instant('validation.max_value', { limit: field.max });

    return this.translate.instant('api.VALIDATION_INVALID');
  }

  /**
   * Returns the list of fields with their applied validators for debugging or external use.
   * @returns An array of field configurations with validator details.
   */
  getFieldsAndValidators(): Array<{ key: string; label: string; type: string; required?: boolean; validators: string[] }> {
    return this.fields.map(field => ({
      key: field.key,
      label: field.label,
      type: field.type,
      required: field.required,
      validators: [
        ...(field.required ? ['required'] : []),
        ...(field.type === 'email' ? ['email'] : []),
        ...(field.minLength ? [`minLength(${field.minLength})`] : []),
        ...(field.maxLength ? [`maxLength(${field.maxLength})`] : []),
        ...(field.pattern ? [`pattern(${field.pattern})`] : []),
        ...(field.min !== undefined ? [`min(${field.min})`] : []),
        ...(field.max !== undefined ? [`max(${field.max})`] : []),
        ...(field.validators ? field.validators.map(v => v.name || 'custom') : [])
      ]
    }));
  }

  isColumnsField(field: FormFieldConfig): boolean {
    return field.key === 'columns';
  }

  trackByColumnRowIndex(_index: number, row: { id: number }): number {
    return row.id;
  }

  addColumnsMappingLine(): void {
    const newId = this.columnRowIdCounter++;
    this.columnsRows = [...this.columnsRows, { id: newId, key: '', aliases: '' }];
    this.lastAddedRowId = newId;
    this.shouldFocusInput = true;
    
    // Sincronizar y marcar como dirty
    this.syncColumnsControlFromRows();
    const columnsControl = this.form.get('columns');
    if (columnsControl) {
      columnsControl.markAsDirty();
      columnsControl.markAsTouched();
      // Emitir cambios de estado
      this.formValidity.emit(this.form.valid);
      this.formDirty.emit(this.form.dirty);
    }
    
    this.cdr.markForCheck();
  }

  private focusOnColumnInput(): void {
    if (this.lastAddedRowId === null || !this.columnKeyInputs) {
      return;
    }

    // Buscar el input que coincida con el lastAddedRowId
    const lastRowIndex = this.columnsRows.findIndex(row => row.id === this.lastAddedRowId);
    if (lastRowIndex === -1) {
      this.shouldFocusInput = false;
      return;
    }

    // Obtener el input de clave en la posición correspondiente
    const inputs = this.columnKeyInputs.toArray();
    const nativeElement = inputs[lastRowIndex]?.nativeElement;
    
    if (nativeElement) {
      nativeElement.focus();
      nativeElement.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
    
    this.shouldFocusInput = false;
  }

  removeColumnsMappingLine(index: number): void {
    this.columnsRows = this.columnsRows.filter((_, i) => i !== index);
    
    // Sincronizar y marcar como dirty
    this.syncColumnsControlFromRows();
    const columnsControl = this.form.get('columns');
    if (columnsControl) {
      columnsControl.markAsDirty();
      columnsControl.markAsTouched();
      // Emitir cambios de estado
      this.formValidity.emit(this.form.valid);
      this.formDirty.emit(this.form.dirty);
    }
  }

  onColumnsRowChange(): void {
    // Sincronizar columnas cuando hay cambios en los inputs
    this.syncColumnsControlFromRows();
    const columnsControl = this.form.get('columns');
    if (columnsControl) {
      columnsControl.markAsDirty();
      columnsControl.markAsTouched();
      // Emitir cambios de estado
      this.formValidity.emit(this.form.valid);
      this.formDirty.emit(this.form.dirty);
    }
  }

  private initColumnsRows(): void {
    const control = this.form.get('columns');
    if (!control) return;

    const parsed = this.parseColumnsValue(control.value);
    const entries = Object.entries(parsed);
    this.columnsRows = entries.length
      ? entries.map(([key, aliases]) => ({
          id: this.columnRowIdCounter++,
          key,
          aliases: aliases.join(', '),
        }))
      : [{ id: this.columnRowIdCounter++, key: '', aliases: '' }];
    this.syncColumnsControlFromRows();
  }

  private syncColumnsControlFromRows(): void {
    const control = this.form.get('columns');
    if (!control) return;

    const normalized = Object.fromEntries(
      this.columnsRows
        .map((row) => ({
          key: row.key.trim(),
          aliases: row.aliases
            .split(',')
            .map((item) => item.trim())
            .filter(Boolean),
        }))
        .filter((row) => row.key.length > 0)
        .map((row) => [row.key, row.aliases]),
    );

    control.setValue(normalized, { emitEvent: false });
  }

  private parseColumnsValue(value: unknown): Record<string, string[]> {
    if (!value) return {};

    if (typeof value === 'string') {
      try {
        const parsed = JSON.parse(value);
        return this.parseColumnsValue(parsed);
      } catch {
        return {};
      }
    }

    if (typeof value === 'object' && !Array.isArray(value)) {
      return Object.fromEntries(
        Object.entries(value as Record<string, unknown>).map(([key, aliases]) => [
          key,
          Array.isArray(aliases) ? aliases.map((item) => String(item)) : [],
        ]),
      );
    }

    return {};
  }
}
