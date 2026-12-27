import { Component, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { TranslateModule } from '@ngx-translate/core';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { MatDialogRef } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';

import { ApiTokenService } from '@app/services/api-token/api-token.service';

export interface ApiTokenCreateResult {
  token: string;
  name: string;
}

@Component({
  selector: 'app-api-token-create-dialog',
  standalone: true,
  imports: [CommonModule, FormsModule, TranslateModule, ...MATERIAL_IMPORTS],
  template: `
    <h2 mat-dialog-title>{{ 'api_token.create_title' | translate }}</h2>

    <mat-dialog-content>
      <!-- Nombre -->
      <mat-form-field appearance="outline" class="full-width">
        <mat-label>Nombre</mat-label>
        <input matInput [(ngModel)]="name" placeholder="brain-sync" maxlength="100" required
               (keydown.enter)="name && scopes.length ? create() : null">
        <mat-hint>{{ 'api_token.name_help' | translate }}</mat-hint>
      </mat-form-field>

      <!-- Scopes -->
      <div class="scopes-section">
        <label class="scopes-label">Permisos</label>
        <mat-checkbox [(ngModel)]="scopeRead" (change)="updateScopes()">Lectura</mat-checkbox>
        <mat-checkbox [(ngModel)]="scopeWrite" (change)="updateScopes()">Escritura</mat-checkbox>
      </div>

      <!-- Caducidad -->
      <mat-form-field appearance="outline" class="full-width">
        <mat-label>{{ 'api_token.expiry_label' | translate }}</mat-label>
        <mat-select [(ngModel)]="expiryPreset" (selectionChange)="onExpiryChange()">
          <mat-option [value]="30">30 días</mat-option>
          <mat-option [value]="90">90 días</mat-option>
          <mat-option [value]="365">365 días</mat-option>
          <mat-option [value]="null">{{ 'api_token.expiry_never' | translate }}</mat-option>
        </mat-select>
      </mat-form-field>

      @if (expiryPreset === null) {
        <mat-card appearance="outlined" class="warning-card">
          <mat-card-content>
            <mat-icon color="warn">warning_amber</mat-icon>
            <span>{{ 'api_token.no_expiry_warning' | translate }}</span>
          </mat-card-content>
        </mat-card>
      }

      @if (error) {
        <div class="error-message">
          <mat-icon color="warn">error</mat-icon>
          <span>{{ error }}</span>
        </div>
      }
    </mat-dialog-content>

    <mat-dialog-actions align="end">
      <button mat-stroked-button mat-dialog-close [disabled]="saving">
        {{ 'common.cancel' | translate }}
      </button>
      <button mat-flat-button color="primary" (click)="create()"
              [disabled]="!name || scopes.length === 0 || saving">
        @if (saving) {
          <mat-spinner diameter="18"></mat-spinner>
        } @else {
          <mat-icon>add</mat-icon>
        }
        {{ 'profile.new_token' | translate }}
      </button>
    </mat-dialog-actions>
  `,
  styles: [`
    .full-width { width: 100%; }
    .scopes-section {
      display: flex;
      flex-direction: column;
      gap: 4px;
      margin-bottom: 16px;
    }
    .scopes-label {
      font-size: 0.875rem;
      color: var(--text-secondary, #666);
      margin-bottom: 4px;
    }
    .warning-card {
      margin-bottom: 16px;
      mat-card-content {
        display: flex;
        align-items: center;
        gap: 8px;
        font-size: 0.8rem;
      }
    }
    .error-message {
      display: flex;
      align-items: center;
      gap: 8px;
      color: var(--color-warn, #d32f2f);
      font-size: 0.875rem;
      margin-bottom: 8px;
    }
  `],
})
export class ApiTokenCreateDialogComponent {
  private readonly apiTokenService = inject(ApiTokenService);
  private readonly dialogRef = inject(MatDialogRef<ApiTokenCreateDialogComponent>);
  private readonly snackBar = inject(MatSnackBar);

  name = '';
  scopeRead = true;
  scopeWrite = false;
  scopes: string[] = ['read'];
  expiryPreset: number | null = 90;
  saving = false;
  error = '';

  updateScopes(): void {
    this.scopes = [];
    if (this.scopeRead) this.scopes.push('read');
    if (this.scopeWrite) this.scopes.push('write');
  }

  onExpiryChange(): void {
    // noop — the binding already updated expiryPreset
  }

  create(): void {
    if (!this.name || this.scopes.length === 0) return;
    this.saving = true;
    this.error = '';

    this.apiTokenService.create({
      name: this.name,
      scopes: this.scopes,
      expires_in_days: this.expiryPreset,
    }).subscribe({
      next: (res) => {
        const data = res.response;
        if (!data?.token) {
          this.error = 'Error al crear el token';
          this.saving = false;
          return;
        }
        this.dialogRef.close({ token: data.token, name: data.name });
      },
      error: (err) => {
        this.error = err.error?.details || 'Error al crear el token';
        this.saving = false;
      },
    });
  }
}