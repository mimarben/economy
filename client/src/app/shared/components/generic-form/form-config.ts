import { FormGroup, ValidatorFn } from '@angular/forms';

export type FormFieldType = 'text' | 'number' | 'email' | 'password' | 'checkbox' | 'select' | 'date';

export interface FormFieldConfig {
  key: string;
  label: string;
  type: 'text' | 'number' | 'email' | 'select' | 'checkbox'| 'date';
  required?: boolean;
  requiredWhen?: (form: FormGroup) => boolean;
  visibleWhen?: (form: FormGroup) => boolean;
  validators?: ValidatorFn[];
  options?: { value: any; label: string }[]; // For select fields
  onChange?: (value: any, form?: any) => void;
  minLength?: number; // For text/email fields
  maxLength?: number; // For text/email fields
  pattern?: string; // For text/email fields
  min?: number; // For number fields
  max?: number; // For number fields
  relation?: string; // For fields that represent a relation to another entity
  ui_type?: 'select' | string; // For custom UI components
  multiple?: boolean; // Enables multi-select values (array)
  defaultValue?: any; // Default value when creating a new record (no initialData)
  fullWidth?: boolean; // Spans every column in a multi-column form
}

