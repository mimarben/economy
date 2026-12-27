import { Component, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { TranslateModule } from '@ngx-translate/core';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';

import { ApiTokenService, ApiTokenSummary } from '@app/services/api-token/api-token.service';
import { ApiTokenCreateDialogComponent, ApiTokenCreateResult } from './api-token-create-dialog.component';

@Component({
  selector: 'app-api-tokens',
  standalone: true,
  imports: [CommonModule, TranslateModule, ...MATERIAL_IMPORTS],
  templateUrl: './api-tokens.component.html',
  styleUrl: './api-tokens.component.scss',
})
export class ApiTokensComponent {
  private readonly apiTokenService = inject(ApiTokenService);
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);

  tokens: ApiTokenSummary[] = [];
  loading = true;
  /** The raw token just created, shown in a banner until dismissed. */
  createdToken: { token: string; name: string } | null = null;

  displayedColumns = ['name', 'prefix', 'scopes', 'expires', 'lastUsed', 'status', 'actions'];

  constructor() {
    this.loadTokens();
  }

  loadTokens(): void {
    this.loading = true;
    this.apiTokenService.list().subscribe({
      next: (res) => {
        this.tokens = res.response ?? [];
        this.loading = false;
      },
      error: () => {
        this.loading = false;
      },
    });
  }

  openCreateDialog(): void {
    const ref = this.dialog.open(ApiTokenCreateDialogComponent, {
      width: '520px',
      disableClose: true,
    });

    ref.afterClosed().subscribe((result: ApiTokenCreateResult | undefined) => {
      if (!result) return;
      this.createdToken = { token: result.token, name: result.name };
      this.loadTokens();
    });
  }

  dismissToken(): void {
    this.createdToken = null;
  }

  copyToken(token: string): void {
    navigator.clipboard.writeText(token).then(() => {
      this.snackBar.open('🔑 ' + token.slice(0, 20) + '… ' + 'Copiado', '', { duration: 3000 });
    });
  }

  confirmRevoke(token: ApiTokenSummary): void {
    const confirmed = confirm(
      `¿Anular el token "${token.name}"? Las aplicaciones que lo usen perderán el acceso inmediatamente.`,
    );
    if (!confirmed) return;

    this.apiTokenService.revoke(token.id).subscribe({
      next: () => {
        this.snackBar.open('Token anulado', '', { duration: 3000 });
        this.loadTokens();
      },
      error: (err) => {
        this.snackBar.open('Error al anular el token', '', { duration: 5000 });
      },
    });
  }

  /** Human-readable scope labels. */
  scopeLabel(scope: string): string {
    return scope === 'read' ? 'Lectura' : scope === 'write' ? 'Escritura' : scope;
  }

  statusColor(status: string): string {
    return status === 'active' ? 'primary' : status === 'expired' ? 'warn' : '';
  }

  /** Whether the token has no expiry date (shown with a warning). */
  get hasNoExpiryTokens(): boolean {
    return this.tokens.some(t => t.status === 'active' && !t.expires_at);
  }
}