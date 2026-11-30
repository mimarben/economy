// app-translate.service.ts
import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { TranslateLoader, TranslateService, TranslationObject } from '@ngx-translate/core';
import { Observable, firstValueFrom, forkJoin, map } from 'rxjs';
import { environment } from '@env/environment';

@Injectable()
export class AppTranslateLoader extends TranslateLoader {
  private readonly http = inject(HttpClient);

  override getTranslation(lang: string): Observable<TranslationObject> {
    const prefix = './assets/i18n/';
    return forkJoin({
      ui: this.http.get<TranslationObject>(`${prefix}${lang}.json`),
      api: this.http.get<TranslationObject>(`${prefix}${lang}.api.json`),
    }).pipe(map(({ ui, api }) => ({ ...ui, api })));
  }
}

@Injectable({
  providedIn: 'root'
})
export class AppTranslateService {
  private availableLanguages: string[] = environment.i18n.availableLanguages;
  private defaultLanguage: string = environment.i18n.defaultLanguage;

  constructor(private translate: TranslateService) {
    this.initialize();
  }

  /**
   * Initialize translation service
   */
  initialize(): void {
    this.translate.addLangs(this.availableLanguages);

    const savedLang = localStorage.getItem('preferredLanguage');
    const browserLang = this.translate.getBrowserLang();

    const lang =
      savedLang && this.availableLanguages.includes(savedLang)
        ? savedLang
        : browserLang && this.availableLanguages.includes(browserLang)
          ? browserLang
          : this.defaultLanguage;

    this.translate.use(lang);
    this.applyDocumentLanguage(lang);
  }

  /**
   * Change application language
   * @param lang Language code to use
   */
  setLanguage(lang: string): void {
    if (this.availableLanguages.includes(lang)) {
      this.translate.use(lang);
      this.applyDocumentLanguage(lang);
      // Persist preference in localStorage
      localStorage.setItem('preferredLanguage', lang);
    } else {
      console.warn(`Language "${lang}" is not available`);
    }
  }

  /**
   * Keep the document's language in sync with the active UI language.
   * Screen readers use <html lang> to choose pronunciation (WCAG 3.1.1).
   */
  private applyDocumentLanguage(lang: string): void {
    document.documentElement.lang = lang;
  }

  /**
   * Get current language
   * @returns Current language code
   */
  getCurrentLanguage(): string {
    return this.translate.getCurrentLang() || this.defaultLanguage;
  }

  /**
   * Get all available languages
   * @returns Array with available language codes
   */
  getAvailableLanguages(): string[] {
    return this.availableLanguages;
  }

  /**
   * Translate a key (synchronous)
   * @param key Translation key
   * @param params Translation parameters (optional)
   * @returns Translated text
   */
  translateKey(key: string, params?: object): string {
    if (!key){return 'error translation'}
    return this.translate.instant(key, params);
  }

  /**
   * Translate a key (asynchronous)
   * @param key Translation key
   * @param params Translation parameters (optional)
   * @returns Promise with translated text
   */
  async translateKeyAsync(key: string, params?: object): Promise<string> {
    return await firstValueFrom(this.translate.get(key, params));
  }

  /**
   * Get an observable for key translation
   * @param key Translation key
   * @param params Translation parameters (optional)
   * @returns Observable with translated text
   */
  getTranslation(key: string, params?: object): Observable<string> {
    return this.translate.get(key, params);
  }

  /**
   * Subscribe to language changes
   * @returns Observable emitted on language changes
   */
  onLangChange(): Observable<any> {
    return this.translate.onLangChange;
  }
}
