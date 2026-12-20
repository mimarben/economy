import { HttpErrorResponse } from '@angular/common/http';
import { OverlayContainer } from '@angular/cdk/overlay';
import { fakeAsync, TestBed, tick } from '@angular/core/testing';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { TranslateService, provideTranslateService } from '@ngx-translate/core';
import { ToastService } from './toast.service';

describe(ToastService.name, () => {
  let service: ToastService;
  let translate: TranslateService;
  let snackBar: jasmine.SpyObj<MatSnackBar>;

  beforeEach(() => {
    snackBar = jasmine.createSpyObj<MatSnackBar>('MatSnackBar', ['open']);
    TestBed.configureTestingModule({
      providers: [
        provideTranslateService(),
        { provide: MatSnackBar, useValue: snackBar },
      ],
    });

    translate = TestBed.inject(TranslateService);
    translate.setTranslation('en', {
      api: { REGISTRATION_ERROR: 'Could not register.', DUPLICATE_EMAIL: 'Email {{email}} already exists.' },
      toasts: { error: 'Try again.', success: 'Saved.', close: 'Dismiss notification' },
    });
    translate.setTranslation('es', {
      api: {
        REGISTRATION_ERROR: 'No se pudo registrar.',
        DUPLICATE_EMAIL: 'El correo {{email}} ya existe.',
        VALIDATION_ERROR: 'Revisa los datos.',
        VALIDATION_REQUIRED: 'Este campo es obligatorio.',
      },
      fields: { email: 'Correo electrónico' },
      toasts: {
        error: 'Inténtalo de nuevo.', success: 'Guardado.', info: 'Información.',
        warning: 'Atención.', close: 'Cerrar notificación',
      },
    });
    service = TestBed.inject(ToastService);
  });

  it('resolves an API message and its parameters in the selected language', () => {
    const body = {
      message: 'DUPLICATE_EMAIL',
      message_params: { email: 'demo@example.com' },
      response: 'REGISTRATION_ERROR',
      details: 'Do not render this legacy detail.',
    };

    translate.use('en');
    service.showError(new HttpErrorResponse({ status: 409, error: body }));
    expect(snackBar.open.calls.mostRecent().args[0]).toBe('Email demo@example.com already exists.');

    translate.use('es');
    service.showError(new HttpErrorResponse({ status: 409, error: body }));
    expect(snackBar.open.calls.mostRecent().args[0]).toBe('El correo demo@example.com ya existe.');
  });

  it('translates legacy response codes and validation entries without exposing unknown text', () => {
    translate.use('es');
    service.showError({
      response: 'VALIDATION_ERROR',
      validation: [
        { field: 'users.0.email', message: 'VALIDATION_REQUIRED' },
        { field: 'unknown_field', message: 'VALIDATION_REQUIRED' },
      ],
    });
    expect(snackBar.open.calls.mostRecent().args[0])
      .toBe('Revisa los datos.\nCorreo electrónico: Este campo es obligatorio.\nEste campo es obligatorio.');

    service.showError({ message: 'Raw backend text' });
    expect(snackBar.open.calls.mostRecent().args[0]).toBe('Inténtalo de nuevo.');
  });

  it('can show a localized success notification for an empty HTTP 204 response', () => {
    translate.use('es');
    service.showToast(null, 'success');

    expect(snackBar.open).toHaveBeenCalledWith('Guardado.', 'Cerrar notificación', jasmine.objectContaining({
      panelClass: 'toast-success',
      duration: 4000,
      horizontalPosition: 'right',
      announcementMessage: 'Guardado.',
      politeness: 'polite',
    }));
  });

  it('configures each notification type and respects display options', () => {
    translate.use('es');
    for (const type of ['success', 'error', 'info', 'warning'] as const) {
      service.showToast(null, type, { duration: 8000, dismissible: false });
      const [message, action, config] = snackBar.open.calls.mostRecent().args;
      expect(action).toBeUndefined();
      expect(config).toEqual(jasmine.objectContaining({
        panelClass: `toast-${type}`,
        duration: 8000,
        horizontalPosition: 'right',
        announcementMessage: message,
        politeness: type === 'error' ? 'assertive' : 'polite',
      }));
    }
  });
});

describe('Material notification rendering', () => {
  it('renders one icon, text-only content, and a working localized close action', fakeAsync(() => {
    TestBed.configureTestingModule({
      imports: [MatSnackBarModule],
      providers: [provideTranslateService()],
    });
    const translate = TestBed.inject(TranslateService);
    translate.setTranslation('es', {
      toasts: { success: '<em>Guardado</em>', close: 'Cerrar notificación' },
    });
    translate.use('es');
    const snackBar = TestBed.inject(MatSnackBar);
    const open = spyOn(snackBar, 'open').and.callThrough();
    TestBed.inject(ToastService).showToast(null, 'success');

    const overlay = TestBed.inject(OverlayContainer).getContainerElement();
    const label = overlay.querySelector<HTMLElement>('.mat-mdc-simple-snack-bar > .mat-mdc-snack-bar-label')!;
    const outer = overlay.querySelector<HTMLElement>('mat-snack-bar-container > .mat-mdc-snackbar-surface > .mat-mdc-snack-bar-label')!;
    expect(label.textContent?.trim()).toBe('<em>Guardado</em>');
    expect(label.querySelector('em')).toBeNull();
    expect(getComputedStyle(label, '::before').content).toBe('"check_circle" / ""');
    expect(getComputedStyle(outer, '::before').content).toBe('none');

    const dismissed = jasmine.createSpy('dismissed');
    open.calls.mostRecent().returnValue.afterDismissed().subscribe(dismissed);
    const button = overlay.querySelector<HTMLButtonElement>('button')!;
    expect(button.textContent?.trim()).toBe('Cerrar notificación');
    button.click();
    tick(1000);
    expect(dismissed).toHaveBeenCalledWith({ dismissedByAction: true });
  }));
});
