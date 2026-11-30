import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { TranslateService, provideTranslateService } from '@ngx-translate/core';
import { HotToastRef, HotToastService } from '@ngxpert/hot-toast';
import { LocalizedToastComponent, ToastService } from './toast.service';

describe(ToastService.name, () => {
  let service: ToastService;
  let translate: TranslateService;
  let toast: jasmine.SpyObj<HotToastService>;
  let close: jasmine.Spy;

  beforeEach(() => {
    toast = jasmine.createSpyObj<HotToastService>('HotToastService', ['error', 'success']);
    close = jasmine.createSpy('close');
    TestBed.configureTestingModule({
      providers: [
        provideTranslateService(),
        { provide: HotToastService, useValue: toast },
        { provide: HotToastRef, useValue: { data: { text: '<em>Demo</em>', dismissible: true }, close } },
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
      toasts: { error: 'Inténtalo de nuevo.', success: 'Guardado.', close: 'Cerrar notificación' },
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
    expect(toast.error.calls.mostRecent().args[1]?.data).toEqual(jasmine.objectContaining({
      text: 'Email demo@example.com already exists.',
    }));

    translate.use('es');
    service.showError(new HttpErrorResponse({ status: 409, error: body }));
    expect(toast.error.calls.mostRecent().args[1]?.data).toEqual(jasmine.objectContaining({
      text: 'El correo demo@example.com ya existe.',
    }));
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
    expect(toast.error.calls.mostRecent().args[1]?.data).toEqual(jasmine.objectContaining({
      text: 'Revisa los datos.\nCorreo electrónico: Este campo es obligatorio.\nEste campo es obligatorio.',
    }));

    service.showError({ message: 'Raw backend text' });
    expect(toast.error.calls.mostRecent().args[1]?.data).toEqual(jasmine.objectContaining({
      text: 'Inténtalo de nuevo.',
    }));
  });

  it('can show a localized success notification for an empty HTTP 204 response', () => {
    translate.use('es');
    service.showToast(null, 'success');

    expect(toast.success.calls.mostRecent().args[1]?.data).toEqual(jasmine.objectContaining({
      text: 'Guardado.',
    }));
  });

  it('renders notification content as text and localizes the dismiss button', () => {
    translate.use('es');
    const fixture = TestBed.createComponent(LocalizedToastComponent);
    fixture.detectChanges();

    const element: HTMLElement = fixture.nativeElement;
    expect(element.querySelector('span')?.textContent).toBe('<em>Demo</em>');
    expect(element.querySelector('em')).toBeNull();
    const button = element.querySelector('button')!;
    expect(button.getAttribute('aria-label')).toBe('Cerrar notificación');
    button.click();
    expect(close).toHaveBeenCalledWith({ dismissedByAction: true });
  });
});
