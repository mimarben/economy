import { HttpErrorResponse } from '@angular/common/http';
import { Component, Injectable, inject } from '@angular/core';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { HotToastRef, HotToastService, ToastOptions } from '@ngxpert/hot-toast';
import { take } from 'rxjs';
import { environment } from '@env/environment';

type ToastType = 'success' | 'error' | 'info' | 'warning';
type Params = Record<string, unknown>;
type DisplayData = { text: string; dismissible: boolean; closeStyle?: Record<string, string> };
type DisplayOptions = Omit<ToastOptions<DisplayData>, 'data'>;

@Component({
  imports: [TranslateModule],
  template: `
    <span class="whitespace-pre-line">{{ ref.data.text }}</span>
    @if (ref.data.dismissible) {
      <button type="button" class="hot-toast-close-btn" [style]="ref.data.closeStyle"
        [attr.aria-label]="'toasts.close' | translate" (click)="ref.close({ dismissedByAction: true })"></button>
    }
  `,
})
export class LocalizedToastComponent {
  protected readonly ref = inject<HotToastRef<DisplayData>>(HotToastRef);
}

function isRecord(value: unknown): value is Params {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function messageKey(value: unknown): string | undefined {
  if (typeof value !== 'string') return undefined;
  if (/^[A-Z][A-Z0-9_]*$/.test(value) && value !== 'NONE') return `api.${value}`;
  if (/^[a-z]\w*(?:\.[\w-]+)+$/i.test(value)) return value;
  return undefined;
}

@Injectable({ providedIn: 'root' })
export class ToastService {
  private readonly toast = inject(HotToastService);
  private readonly translate = inject(TranslateService);

  showToast(payload: unknown, type: ToastType = 'info', options?: DisplayOptions): void {
    this.showApiMessage(payload, type, `toasts.${type}`, options);
  }

  showError(error: unknown, fallbackKey = 'toasts.error'): void {
    if (error instanceof HttpErrorResponse) {
      this.showApiMessage(error.error, 'error', fallbackKey, undefined, `toasts.http_${error.status}`);
    } else {
      this.showApiMessage(error, 'error', fallbackKey);
    }
  }

  error(key: string, params?: Params): void {
    this.showLocalMessage('error', key, params);
  }

  success(key: string, params?: Params): void {
    this.showLocalMessage('success', key, params);
  }

  warning(key: string, params?: Params): void {
    this.showLocalMessage('warning', key, params);
  }

  info(key: string, params?: Params): void {
    this.showLocalMessage('info', key, params);
  }

  private showLocalMessage(type: ToastType, key: string, params?: Params): void {
    this.showTranslated(type, [key], `toasts.${type}`, params);
  }

  private showApiMessage(
    payload: unknown,
    type: ToastType,
    fallbackKey: string,
    options?: DisplayOptions,
    statusKey?: string,
  ): void {
    const body = isRecord(payload) ? payload : {};
    const keys = [body['message'], body['response'], body['code'], body['detail'], body['details']]
      .map(messageKey)
      .filter((key): key is string => key !== undefined);
    if (statusKey) keys.push(statusKey);
    const params = isRecord(body['message_params']) ? body['message_params'] : undefined;
    const validation = Array.isArray(body['validation'])
      ? body['validation'].flatMap((entry: unknown) => {
          if (!isRecord(entry) || typeof entry['field'] !== 'string') return [];
          const key = messageKey(entry['message']);
          const field = entry['field'].split('.').reverse().find((part) => /^[a-z][a-z0-9_]*$/i.test(part));
          return key ? [{ key, fieldKey: field ? `fields.${field}` : undefined }] : [];
        })
      : [];
    this.showTranslated(type, keys, fallbackKey, params, options, validation);
  }

  private showTranslated(
    type: ToastType,
    keys: string[],
    fallbackKey: string,
    params?: Params,
    options?: DisplayOptions,
    validation: { key: string; fieldKey?: string }[] = [],
  ): void {
    const generic = `toasts.${type}`;
    const validationKeys = validation.flatMap(({ key, fieldKey }) => fieldKey ? [key, fieldKey] : [key]);
    const requested = [...new Set([...keys, fallbackKey, generic, ...validationKeys])];
    this.translate.get(requested, params).pipe(take(1)).subscribe((translations) => {
      const lookup = (key: string) => {
        const text: unknown = translations[key];
        return typeof text === 'string' && text !== key && text.trim() ? text : undefined;
      };
      const selected = keys.map(lookup).find((text) => text !== undefined);
      if (!selected && keys.length && !environment.production) {
        console.warn('Unrecognized notification translation keys:', keys);
      }
      const text = selected ?? lookup(fallbackKey) ?? lookup(generic);
      if (!text) {
        console.error('Notification translation unavailable:', generic);
        return;
      }
      const details = validation.flatMap(({ key, fieldKey }) => {
        const detail = lookup(key);
        const field = fieldKey ? lookup(fieldKey) : undefined;
        return detail ? [field ? `${field}: ${detail}` : detail] : [];
      });
      this.toast[type](LocalizedToastComponent, {
        duration: 4000,
        className: `toast-${type}`,
        ...options,
        dismissible: false,
        data: {
          text: [text, ...details].join('\n'),
          dismissible: options?.dismissible ?? true,
          closeStyle: options?.closeStyle,
        },
      });
    });
  }
}
