/**
 * HTTP Interceptor for centralized request/response handling
 * Handles:
 * - Adding authorization headers
 * - Global request/response logging
 * - Error handling
 * - Request/response transformation
 */

import { Injectable } from '@angular/core';
import {
  HttpRequest,
  HttpHandler,
  HttpEvent,
  HttpInterceptor,
  HttpResponse,
  HttpErrorResponse,
} from '@angular/common/http';
import { Observable, throwError, BehaviorSubject } from 'rxjs';
import { catchError, tap, switchMap, filter, take } from 'rxjs/operators';
import { AuthService } from '../auth/auth.service';
import { Router } from '@angular/router';
import { environment } from '@env/environment';
import { Injector } from '@angular/core';
import { TranslateService } from '@ngx-translate/core';

@Injectable()
export class HttpInterceptorService implements HttpInterceptor {
  private isRefreshing = false;
  private refreshTokenSubject: BehaviorSubject<string | null> = new BehaviorSubject<string | null>(null);

  constructor(private injector: Injector) {}

  /**
   * Intercept all HTTP requests
   */
  intercept(
    request: HttpRequest<unknown>,
    next: HttpHandler
  ): Observable<HttpEvent<unknown>> {
    // Add default headers to all requests
    const modifiedRequest = this.addHeaders(request);

    // Log request in development
    if (!environment.production) {
      this.logRequest(modifiedRequest);
    }

    // Handle request and errors
    return next.handle(modifiedRequest).pipe(
      // Log successful responses
      tap((event) => {
        if (event instanceof HttpResponse) {
          if (!environment.production) {
            this.logResponse(event);
          }
        }
      }),
      // Handle errors globally
      catchError((error: HttpErrorResponse) => {
        if (error.status === 401 && !request.url.includes('/auth/login') && !request.url.includes('/auth/refresh')) {
          return this.handle401Error(request, next);
        }
        this.handleError(error);
        return throwError(() => error);
      })
    );
  }

  /**
   * Add headers to request
   */
  private addHeaders(request: HttpRequest<unknown>): HttpRequest<unknown> {
    let headers = request.headers;
    if (request.url.startsWith(`${environment.apiUrl}/`) && !headers.has('Accept-Language')) {
      const locale = this.injector.get(TranslateService);
      headers = headers.set('Accept-Language', locale.getCurrentLang() || environment.i18n.defaultLanguage);
    }

    // Add Content-Type if not already set and it's a POST/PATCH request
    if (!headers.has('Content-Type') && ['POST', 'PATCH'].includes(request.method)) {
      headers = headers.set('Content-Type', 'application/json');
    }

    // Add Authorization header if token exists and request doesn't already define one
    const token = this.getAuthToken();
    const isAuthRequest = request.url.includes('/auth/login') || request.url.includes('/auth/refresh');
    const hasAuthorizationHeader = headers.has('Authorization');

    if (token && !request.url.includes('assets') && !isAuthRequest && !hasAuthorizationHeader) {
      headers = headers.set('Authorization', `Bearer ${token}`);

      const authService = this.injector.get(AuthService);
      authService.registerUserActivity();
    }

    return request.clone({ headers });
  }

  /**
   * Get auth token from localStorage
   */
  private getAuthToken(): string | null {
    return localStorage.getItem('auth_token');
  }

  /**
   * Log request details in development
   */
  private logRequest(request: HttpRequest<unknown>): void {
    console.log('%c[HTTP REQUEST]', 'color: blue; font-weight: bold', {
      method: request.method,
      url: request.url,
      headers: request.headers,
      body: request.body,
      timestamp: new Date().toISOString(),
    });
  }

  /**
   * Log response details in development
   */
  private logResponse(response: HttpResponse<unknown>): void {
    console.log('%c[HTTP RESPONSE]', 'color: green; font-weight: bold', {
      status: response.status,
      url: response.url,
      body: response.body,
      timestamp: new Date().toISOString(),
    });
  }

  /**
   * Handle HTTP errors
   */
  private handleError(error: HttpErrorResponse): void {
    let errorMessage = 'An unexpected error occurred';

    if (error.error instanceof ErrorEvent) {
      // Client-side error
      errorMessage = `Error: ${error.error.message}`;
    } else {
      // Server-side error
      if (error.error?.message) {
        errorMessage = error.error.message;
      } else if (error.error?.detail) {
        errorMessage = error.error.detail;
      } else {
        switch (error.status) {
          case 0:
            errorMessage = 'Network error: unable to connect to server';
            break;
          case 400:
            errorMessage = 'Bad request: please check your input';
            break;
          case 401:
            errorMessage = 'Unauthorized: please log in again';
            // handle401Error will handle the retry or the redirect if retry fails
            break;
          case 403:
            errorMessage = 'Forbidden: you do not have permission';
            break;
          case 404:
            errorMessage = 'Not found: the requested resource does not exist';
            break;
          case 409:
            errorMessage = 'Conflict: this item already exists';
            break;
          case 422:
            errorMessage = 'Validation error: please check your input';
            break;
          case 500:
            errorMessage = 'Server error: please try again later';
            break;
          case 503:
            errorMessage = 'Service unavailable: please try again later';
            break;
          default:
            errorMessage = `Error ${error.status}: ${error.statusText}`;
        }
      }
    }

    // Log in development
    if (!environment.production) {
      console.error('%c[HTTP ERROR]', 'color: red; font-weight: bold', {
        status: error.status,
        statusText: error.statusText,
        message: errorMessage,
        url: error.url,
        error: error.error,
        timestamp: new Date().toISOString(),
      });
    }
  }

  /**
   * Handle 401 Unauthorized
   * Redirect to login and clear auth token
   */
  private handleUnauthorized(): void {
    const authService = this.injector.get(AuthService);
    authService.logout();
    const router = this.injector.get(Router);
    router.navigate(['/login']);
  }

  /**
   * Refresh Token and retry failed request
   */
  private handle401Error(request: HttpRequest<any>, next: HttpHandler): Observable<HttpEvent<any>> {
    if (!this.isRefreshing) {
      this.isRefreshing = true;
      this.refreshTokenSubject.next(null);

      const authService = this.injector.get(AuthService);

      if (authService.isSessionExpiredByInactivity()) {
        this.isRefreshing = false;
        this.handleUnauthorized();
        return throwError(() => new Error('Session expired by inactivity'));
      }

      return authService.refreshToken().pipe(
        switchMap((tokenResponse: any) => {
          this.isRefreshing = false;
          const newToken = localStorage.getItem('auth_token');
          this.refreshTokenSubject.next(newToken);
          return next.handle(this.addHeaders(request));
        }),
        catchError((err) => {
          this.isRefreshing = false;
          this.handleUnauthorized();
          return throwError(() => err);
        })
      );
    } else {
      return this.refreshTokenSubject.pipe(
        filter(token => token != null),
        take(1),
        switchMap(jwt => {
          return next.handle(this.addHeaders(request));
        })
      );
    }
  }
}
