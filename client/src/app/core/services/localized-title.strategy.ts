import { Injectable, inject } from '@angular/core';
import { Title } from '@angular/platform-browser';
import { PRIMARY_OUTLET, RouterStateSnapshot, TitleStrategy } from '@angular/router';
import { TranslateService } from '@ngx-translate/core';
import { Subscription, combineLatest } from 'rxjs';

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
  private titleSubscription?: Subscription;

  override updateTitle(snapshot: RouterStateSnapshot): void {
    this.titleSubscription?.unsubscribe();
    let key: unknown;
    for (let route = snapshot.root; route; ) {
      key = route.data['title'] ?? key;
      const child = route.children.find((candidate) => candidate.outlet === PRIMARY_OUTLET);
      if (!child) break;
      route = child;
    }
    if (typeof key !== 'string' || key.length === 0) {
      this.title.setTitle('Economy');
      return;
    }
    this.titleSubscription = combineLatest([
      this.translate.stream('app.title'),
      this.translate.stream(key),
    ]).subscribe(([app, label]) => {
      // stream() emite la propia clave si no existe; mejor no duplicar.
      this.title.setTitle(label === key ? app : `${label} · ${app}`);
    });
  }
}
