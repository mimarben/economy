import { TranslateModule } from '@ngx-translate/core';
import { Component, Inject } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { CommonModule } from '@angular/common';
import { FormBuilder, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';


import { UserBase as User, USER_ROLE_OPTIONS } from '@users_models/UserBase';
import { UserService } from '@users_services/user.service';
import { ApiResponse } from '@app/models/core/APIResponse';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { SearchableSelectComponent } from '@shared/searchable-select/searchable-select.component';
@Component({
  selector: 'app-user-form-dialog',
  imports: [TranslateModule, CommonModule,
            ...MATERIAL_IMPORTS,
            ReactiveFormsModule,
            SearchableSelectComponent],
  templateUrl: './user-form-dialog.component.html',
  styleUrl: './user-form-dialog.component.css'
})
export class UserFromDialogComponent {
  errorMessage: string | null = null; // Add errorMessage property
  isLoading = false;
  userForm: FormGroup;
  isEditMode = false;
  hide: boolean = true;
  isResetting = false;
  temporaryPassword: string | null = null;
  public roles = USER_ROLE_OPTIONS;
  constructor(
    private fb: FormBuilder,
    public dialogRef: MatDialogRef<UserFromDialogComponent>,
    @Inject(MAT_DIALOG_DATA) public data: User,
    private userService: UserService,
    private toastService: ToastService) {
      this.isEditMode = !!data?.id;
      this.userForm = this.fb.group({
        id: [this.isEditMode ? data.id : null],
        name: [this.isEditMode ? data.name : '', [Validators.required, Validators.minLength(2)]],
        surname1: [this.isEditMode ? data.surname1 : '', [Validators.required]],
        surname2: [this.isEditMode ? data.surname2 : ''], // Opcional
        email: [this.isEditMode ? data.email : '', [Validators.required, Validators.email]],
        telephone: [this.isEditMode ? data.telephone : null, [Validators.pattern(/^\d{9}$/)]],
        dni: [this.isEditMode ? data.dni : '', [Validators.required, this.validateDNI]],
        active: [this.isEditMode ? data.active : true],
        role: [this.isEditMode ? data.role : 'user', [Validators.required]],
        password: ['', this.isEditMode ? [] : [Validators.required, this.passwordValidator]],
      });
    }

    validateDNI(control: any) {
      const value = control.value;
      const dniRegex = /^[0-9]{8}[A-Za-z]$/;

      if (!dniRegex.test(value)) {
        return { invalidDNI: true };
      }

      const dniLetters = "TRWAGMYFPDXBNJZSQVHLCKE";
      const numbers = value.slice(0, 8);
      const letter = value.slice(-1).toUpperCase();

      const expectedLetter = dniLetters[parseInt(numbers, 10) % 23];

      return letter === expectedLetter ? null : {
        invalidDNI: true,
        message: `ID ${numbers} is invalid.The expected letter is'${expectedLetter}'.`
      };
    }

    passwordValidator(control: any) {
      const value = control.value;
      if (!value || value.length < 8) {
        return null;
      }
      const passwordRegex = /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*¿?&_!¡€#|/(){}-])[A-Za-z\d@$!%*?&]{8,}$/;

      if (!passwordRegex.test(value)) {
          return { strongPassword: true };
      }
      return null;
  }
  get formControls() {
    return this.userForm.controls;
  }
    updateUser() {
      this.errorMessage = null;
      this.isLoading = true;
      if (this.userForm.valid) {
        const userData = this.userForm.value;
        console.log('User data:', userData);
        if (this.isEditMode && this.data?.id) {
        console.log('User ID:', this.userForm.value.id);
        this.userService.updateUser(this.data.id!, userData).subscribe({
          next: (response: ApiResponse<User>) => {
            this.isLoading = false;
            this.toastService.showToast(response,environment.toastType.Success, {});
          },
          error: (error: any) => {
            console.error('Error updating user:', error.error);
            this.isLoading = false;
            this.toastService.showError(error);
            this.dialogRef.close(this.userForm.value);
          }
        });
      }
      else {
        this.userService.createUser(userData).subscribe({
          next: (response: ApiResponse<User>) => {
            this.isLoading = false;
            this.toastService.showToast(response, environment.toastType.Success, {});
            this.dialogRef.close(response.response); // Devuelve el usuario creado
          },
          error: (error: any) => {
            console.error('Error creating user:', error.error);
            this.isLoading = false;
            this.errorMessage = 'crud.create_user';
            this.toastService.showError(error);
          }
        });
      }
        this.dialogRef.close(this.userForm.value);
      }

    }

  onCancel() {
    this.dialogRef.close();
  }

  regeneratePassword() {
    if (!this.data?.id || this.isResetting) {
      return;
    }
    this.isResetting = true;
    this.temporaryPassword = null;
    this.userService.resetPassword(this.data.id!).subscribe({
      next: (response) => {
        this.isResetting = false;
        this.temporaryPassword = response.response?.temporary_password ?? null;
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (error: any) => {
        this.isResetting = false;
        this.toastService.showError(error);
      }
    });
  }

}
