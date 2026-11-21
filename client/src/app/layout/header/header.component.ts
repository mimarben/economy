import { Component, Output, EventEmitter, OnDestroy } from '@angular/core';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { SHARED_IMPORTS } from '@app/utils/shared.imports';
import { AppTranslateService } from '@app/utils/app-translate.service';
import { AuthService } from '@services/auth/auth.service';
import { Router } from '@angular/router';
import { Subscription } from 'rxjs';
import { environment } from '@env/environment';

interface LanguageOption {
  value: string;
  name: string;
}

const LANGUAGE_NAMES: Record<string, string> = {
  es: 'Español',
  en: 'English',
};

@Component({
  selector: 'app-header',
  standalone:true,
  imports: [
    ...MATERIAL_IMPORTS,
    ...SHARED_IMPORTS
  ],
  templateUrl: './header.component.html',
  styleUrl: './header.component.scss'
})
export class HeaderComponent implements OnDestroy {
  @Output() toggleSidenav = new EventEmitter<void>()

  readonly userLabel: string;
  readonly userEmail: string;
  readonly userInitial: string;

  readonly languages: LanguageOption[] = environment.i18n.availableLanguages.map(
    value => ({ value, name: LANGUAGE_NAMES[value] ?? value })
  );
  currentLanguage: string;

  readonly notifications: string[] = [];

  private langSubscription?: Subscription;

  constructor(
    private authService: AuthService,
    private appTranslate: AppTranslateService,
    private router: Router
  ){
    this.userEmail = this.authService.getUserEmail() ?? '';
    this.userLabel = this.userEmail.split('@')[0] || 'usuario';
    this.userInitial = this.userLabel.charAt(0).toUpperCase();
    this.currentLanguage = this.appTranslate.getCurrentLanguage();
    this.langSubscription = this.appTranslate.onLangChange()
      .subscribe(({ lang }) => {
        this.currentLanguage = lang;
      });
  }

  ngOnDestroy(): void {
    this.langSubscription?.unsubscribe();
  }

  toggleMenu(){
    this.toggleSidenav.emit();
  }

  changeLanguage(lang: string): void {
    this.appTranslate.setLanguage(lang);
  }

  toggleFullscreen(): void {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen().catch(() => {});
    }
  }

  goToProfile() {
    this.router.navigate(['/profile']);
  }

  logout() {
    this.authService.logout();
    this.router.navigate(['/login']);
  }
}
