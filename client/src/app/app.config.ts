import { ApplicationConfig, provideZoneChangeDetection, ErrorHandler } from '@angular/core';
import { provideRouter, TitleStrategy } from '@angular/router';
import { provideHttpClient, HTTP_INTERCEPTORS, withInterceptorsFromDi } from '@angular/common/http';

import { routes } from './app.routes';

import { provideTranslateLoader, provideTranslateService } from '@ngx-translate/core';

import { provideCharts, withDefaultRegisterables } from 'ng2-charts';

import { environment } from '../environments/environment';
import { HttpInterceptorService } from '@core_services/http.interceptor';
import { ErrorHandlerService } from '@core_services/error-handler.service';
import { provideMaterialDateConfig } from '@app/utils/material.imports';
import { LocalizedTitleStrategy } from '@app/core/services/localized-title.strategy';
import { AppTranslateLoader } from '@app/utils/app-translate.service';
import { AllCommunityModule, ModuleRegistry } from 'ag-grid-community';

ModuleRegistry.registerModules([AllCommunityModule]);

export const appConfig: ApplicationConfig = {
  providers: [
    provideZoneChangeDetection({ eventCoalescing: true }),

    provideRouter(routes),

    provideHttpClient(withInterceptorsFromDi()),

    // Título del documento localizado por cada ruta (data.title = clave i18n)
    { provide: TitleStrategy, useClass: LocalizedTitleStrategy },

    provideTranslateService({
      fallbackLang: environment.i18n.defaultLanguage,
      loader: provideTranslateLoader(AppTranslateLoader)
    }),

    ...provideMaterialDateConfig(),

    provideCharts(withDefaultRegisterables()),

    // ✅ Register Global HTTP Interceptor
    {
      provide: HTTP_INTERCEPTORS,
      useClass: HttpInterceptorService,
      multi: true,
    },

    // ✅ Register Global Error Handler
    {
      provide: ErrorHandler,
      useClass: ErrorHandlerService,
    }
  ]
};
