import { TranslateModule } from '@ngx-translate/core';
/**
 * Category Rule Form Component
 * 
 * Reactive form for creating/editing categorization rules.
 * Validates regex patterns in real-time.
 */

import { Component, OnInit, Inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ReactiveFormsModule, FormBuilder, FormGroup, Validators, FormsModule } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { MatSliderModule } from '@angular/material/slider';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';

import { CategoryRule } from '../../../services/rules/category-rule.service';
import { regexValidator } from '../../../utils/validators/regex.validator';
import { SearchableSelectComponent } from '@shared/searchable-select/searchable-select.component';

interface DialogData {
  mode: 'create' | 'edit';
  rule?: CategoryRule;
  categoryOptions: Record<'expense' | 'income' | 'investment', Array<{ value: number; label: string }>>;
}

@Component({
  selector: 'app-category-rule-form',
  standalone: true,
  imports: [
    TranslateModule,
    CommonModule,
    ReactiveFormsModule,
    FormsModule,
    ...MATERIAL_IMPORTS,
    MatSliderModule,
    SearchableSelectComponent,
  ],
  templateUrl: './category-rule-form.component.html',
  styleUrls: ['./category-rule-form.component.scss'],
})
export class CategoryRuleFormComponent implements OnInit {
  form: FormGroup;
  mode: 'create' | 'edit';
  patternHint = '';
  testDescription = '';
  testResult: boolean | null = null;

  // Transaction types
  transactionTypes = [
    { value: 'expense', label: 'enum.type.expense' },
    { value: 'income', label: 'enum.type.income' },
    { value: 'investment', label: 'enum.type.investment' },
  ];

  constructor(
    private fb: FormBuilder,
    private dialogRef: MatDialogRef<CategoryRuleFormComponent>,
    @Inject(MAT_DIALOG_DATA) public data: DialogData
  ) {
    this.mode = data.mode;
    this.form = this.createForm();
    this.form.get('type')?.valueChanges.subscribe(type => {
      if (!type) return;
      const categoryControl = this.form.get('category_id');
      const options = this.data.categoryOptions[type as keyof DialogData['categoryOptions']] ?? [];
      const current = categoryControl?.value;
      if (!options.some(option => option.value === current)) {
        categoryControl?.setValue(options[0]?.value ?? null);
      }
    });
  }

  ngOnInit(): void {
    if (this.mode === 'edit' && this.data.rule) {
      this.form.patchValue(this.data.rule);
    }
  }

  /**
   * Create the reactive form.
   */
  private createForm(): FormGroup {
    return this.fb.group({
      name: ['', [Validators.required, Validators.minLength(3)]],
      pattern: ['', [Validators.required, regexValidator()]],
      type: ['expense', [Validators.required]],
      category_id: [null, [Validators.required, Validators.min(1)]],
      priority: [100, [Validators.required, Validators.min(0)]],
      is_active: [true],
      ignore_in_analysis: [false],
    });
  }

  /**
   * Get error message for a form field.
   */
  getErrorMessage(fieldName: string): string {
    const control = this.form.get(fieldName);

    if (!control || !control.errors || !control.touched) {
      return '';
    }

    if (control.hasError('required')) {
      return 'api.VALIDATION_REQUIRED';
    }

    if (control.hasError('minlength')) {
      return 'api.VALIDATION_TOO_SHORT';
    }

    if (control.hasError('invalidRegex')) {
      return 'validation.regex';
    }

    if (fieldName === 'category_id' && control.hasError('min')) {
      return 'validation.category';
    }

    return 'api.VALIDATION_INVALID';
  }

  getCategoryOptions(): Array<{ value: number; label: string }> {
    const type = this.form.get('type')?.value as 'expense' | 'income' | 'investment';
    return this.data.categoryOptions[type] ?? [];
  }

  /**
   * Test the regex pattern against a sample description.
   */
  testPattern(): void {
    if (!this.testDescription.trim()) {
      this.testResult = null;
      return;
    }

    const patternControl = this.form.get('pattern');
    if (!patternControl || patternControl.invalid) {
      this.testResult = null;
      return;
    }

    try {
      const regex = new RegExp(patternControl.value, 'i');
      this.testResult = regex.test(this.testDescription);
    } catch (e) {
      this.testResult = null;
    }
  }

  /**
   * Update pattern hint based on input.
   */
  onPatternChange(): void {
    const pattern = this.form.get('pattern');
    if (pattern && pattern.valid) {
      this.patternHint = 'rule_form.regex_valid';
    } else if (pattern && pattern.invalid && pattern.touched) {
      this.patternHint = 'validation.regex';
    } else {
      this.patternHint = '';
    }
  }

  /**
   * Submit the form.
   */
  onSubmit(): void {
    if (this.form.valid) {
      this.dialogRef.close(this.form.value);
    }
  }

  /**
   * Cancel the dialog.
   */
  onCancel(): void {
    this.dialogRef.close();
  }
}
