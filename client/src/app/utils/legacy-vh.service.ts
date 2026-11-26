import { Injectable, OnDestroy, afterNextRender, inject } from '@angular/core';
import { DOCUMENT } from '@angular/common';

/**
 * Fallback de `100dvh` para navegadores que no soportan la unidad.
 *
 * El CSS declara tres valores: `100vh`, `100dvh` y, debajo,
 * `calc(100dvh - var(--vh, 0px))`. Donde `dvh` existe gana la segunda y este
 * servicio no hace nada (la tercera se resuelve con `--vh` sin definir, 0px,
 * y da el mismo valor). Donde no existe, la segunda es inválida en tiempo de
 * parseo y la tercera solo se resuelve si `--vh` está definido — por eso aquí
 * medimos el alto del viewport visual y lo exponemos en píxeles, siguiendo los
 * cambios de la barra de URL móvil.
 */
@Injectable({ providedIn: 'root' })
export class LegacyVhService implements OnDestroy {
  private readonly document = inject(DOCUMENT);
  private onViewportResize?: () => void;

  constructor() {
    afterNextRender(() => {
      const window = this.document.defaultView;
      const viewport = window?.visualViewport;
      if (!window || !viewport || this.supportsDvh(window)) {
        return;
      }
      this.onViewportResize = () => this.update(viewport.height);
      this.onViewportResize();
      // `resize` en visualViewport funciona incluso en Safari antiguos,
      // donde ResizeObserver sobre el viewport no está disponible.
      viewport.addEventListener('resize', this.onViewportResize);
      viewport.addEventListener('scroll', this.onViewportResize);
    });
  }

  ngOnDestroy(): void {
    const viewport = this.document.defaultView?.visualViewport;
    if (viewport && this.onViewportResize) {
      viewport.removeEventListener('resize', this.onViewportResize);
      viewport.removeEventListener('scroll', this.onViewportResize);
    }
  }

  private update(height: number): void {
    this.document.documentElement.style.setProperty('--vh', `${height}px`);
  }

  /** Comprueba si el navegador resuelve `dvh` midiendo un elemento sonda. */
  private supportsDvh(window: Window): boolean {
    const probe = this.document.createElement('div');
    probe.style.cssText = 'position:fixed;top:0;height:1px;visibility:hidden';
    probe.style.height = '100dvh';
    this.document.body.appendChild(probe);
    const height = window.getComputedStyle(probe).height;
    probe.remove();
    // Sin soporte, la asignación se descarta y el sonda sigue midiendo 1px.
    return height !== '1px';
  }
}
