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
  readonly canViewAsUser: boolean;

  userRole: string | null;
  isViewAsUser: boolean;

  readonly languages: LanguageOption[] = environment.i18n.availableLanguages.map(
    value => ({ value, name: LANGUAGE_NAMES[value] ?? value })
  );
  currentLanguage: string;

  readonly notifications: string[] = [];

  private langSubscription?: Subscription;
  private viewAsUserSubscription?: Subscription;

  constructor(
    private authService: AuthService,
    private appTranslate: AppTranslateService,
    private router: Router
  ){
    this.userEmail = this.authService.getUserEmail() ?? '';
    this.userLabel = this.userEmail.split('@')[0];
    this.userInitial = this.userLabel.charAt(0).toUpperCase();
    this.canViewAsUser = this.authService.getRealRole() === 'administrator';
    this.isViewAsUser = this.authService.isViewAsUser();
    this.userRole = this.authService.getUserRole();
    this.currentLanguage = this.appTranslate.getCurrentLanguage();
    this.langSubscription = this.appTranslate.onLangChange()
      .subscribe(({ lang }) => {
        this.currentLanguage = lang;
      });
    this.viewAsUserSubscription = this.authService.viewAsUser$
      .subscribe(isViewAsUser => {
        this.isViewAsUser = isViewAsUser;
        this.userRole = this.authService.getUserRole();
      });
  }

  ngOnDestroy(): void {
    this.langSubscription?.unsubscribe();
    this.viewAsUserSubscription?.unsubscribe();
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

  toggleViewAsUser(): void {
    const enable = !this.isViewAsUser;
    this.authService.setViewAsUser(enable);
    // Leaving the admin area is the only way to honour the simulated role
    // immediately: adminGuard would reject the current route on next navigation.
    if (enable && this.router.url.startsWith('/users')) {
      this.router.navigate(['/']);
    }
  }

  logout() {
    this.authService.logout();
    this.router.navigate(['/login']);
  }
}
