import { Component, NgZone, OnDestroy, OnInit, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { AuthService } from '@auth_services/auth.service';
import { LegacyVhService } from '@app/utils/legacy-vh.service';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, TranslateModule],
  template: `<router-outlet></router-outlet>`
})
export class AppComponent implements OnInit, OnDestroy {
  private readonly legacyVh = inject(LegacyVhService);
  private readonly zone = inject(NgZone);

  constructor(
    private authService: AuthService
  ){}

  private readonly listeners: Array<[EventTarget, string, EventListener, AddEventListenerOptions]> = [];

  ngOnInit(): void {
    // El registro de actividad ya está throttled en el servicio; fuera del
    // zoneo evita un ciclo de change detection en cada mousemove o scroll.
    this.zone.runOutsideAngular(() => {
      const track = () => this.authService.registerUserActivity();
      const passive: AddEventListenerOptions = { passive: true };
      const targets: Array<[EventTarget, string[], AddEventListenerOptions | undefined]> = [
        [document, ['click', 'keydown', 'touchstart', 'touchmove', 'mousemove', 'pointerdown'], { passive: true }],
        [window, ['scroll', 'wheel'], { passive: true }],
      ];
      for (const [target, events, options] of targets) {
        for (const type of events) {
          target.addEventListener(type, track, options);
          this.listeners.push([target, type, track, options ?? passive]);
        }
      }
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') {
          track();
        }
      });
    });
  }

  ngOnDestroy(): void {
    for (const [target, type, listener, options] of this.listeners) {
      target.removeEventListener(type, listener, options);
    }
    this.listeners.length = 0;
  }
}
