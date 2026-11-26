import { Injectable, inject } from '@angular/core';
import { Title } from '@angular/platform-browser';
import { RouterStateSnapshot, TitleStrategy } from '@angular/router';
import { TranslateService } from '@ngx-translate/core';
import { combineLatest } from 'rxjs';

/**
 * Título de documento localizado.
 *
 * Las rutas declaran en `data.title` una clave de i18n; se resuelve con
 * `TranslateService.stream`, que espera a que el bundle de idioma esté
 * cargado (evita el pico de clave en bruto en la primera navegación). Al
 * cambiar de idioma se recalcula el título de la ruta activa.
 * WCAG 2.4.2 — Page Titled.
 */
@Injectable({ providedIn: 'root' })
export class LocalizedTitleStrategy extends TitleStrategy {
  private readonly title = inject(Title);
  private readonly translate = inject(TranslateService);
  private lastState?: RouterStateSnapshot;

  constructor() {
    super();
    this.translate.onLangChange.subscribe(() => {
      if (this.lastState) {
        this.updateTitle(this.lastState);
      }
    });
  }

  override updateTitle(snapshot: RouterStateSnapshot): void {
    this.lastState = snapshot;
    const key = snapshot.root.data['title'];
    if (typeof key !== 'string' || key.length === 0) {
      this.title.setTitle('Economy');
      return;
    }
    combineLatest([
      this.translate.stream('app.title'),
      this.translate.stream(key),
    ]).subscribe(([app, label]) => {
      // stream() emite la propia clave si no existe; mejor no duplicar.
      this.title.setTitle(label === key ? app : `${label} · ${app}`);
    });
  }
}
