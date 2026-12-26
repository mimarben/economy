/**
 * Global Error Handler Service
 * Centralized error handling for HTTP requests and business logic
 */

import { Injectable, ErrorHandler, Injector } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';

export interface ApiError {
  code: string;
  message: string;
  details?: any;
  statusCode?: number;
}

@Injectable({
  providedIn: 'root'
})
export class ErrorHandlerService implements ErrorHandler {
  constructor(private injector: Injector) {}

  /**
   * Global error handler - catches all unhandled errors
   */
  handleError(error: Error | HttpErrorResponse): void {
    const apiError = this.parseError(error);
    this.logError(apiError);

    // Runtime errors must not recursively create UI work from the global
    // error handler. Feature HTTP handlers already show API notifications;
    // only an unhandled HTTP error is safe to surface here.
    if (error instanceof HttpErrorResponse) {
      this.injector.get(ToastService).showError(error);
    }
  }

  /**
   * Parse error into standardized format
   */
  private parseError(error: Error | HttpErrorResponse): ApiError {
    if (error instanceof HttpErrorResponse) {
      return this.parseHttpError(error);
    }
    return this.parseClientError(error);
  }

  /**
   * Parse HTTP errors (from backend)
   */
  private parseHttpError(error: HttpErrorResponse): ApiError {
    const statusCode = error.status;
    let code = 'HTTP_ERROR';
    let message = 'An unexpected error occurred';

    // Parse backend error response
    if (error.error instanceof Object) {
      code = error.error.code || error.error.response || `HTTP_${statusCode}`;
      message = error.error.message || error.error.details || error.error.detail || error.statusText;
    }

    return {
      code,
      message,
      statusCode,
      details: error.error,
    };
  }

  /**
   * Parse client-side errors
   */
  private parseClientError(error: Error): ApiError {
    return {
      code: 'CLIENT_ERROR',
      message: error.message || 'An unexpected client error occurred',
      details: { stack: error.stack },
    };
  }

  /**
   * Log error to console in development
   */
  private logError(error: ApiError): void {
    if (!environment.production) {
      console.error('[ERROR]', {
        code: error.code,
        message: error.message,
        details: error.details,
        statusCode: error.statusCode,
        timestamp: new Date().toISOString(),
      });
    }
  }

  /**
   * Formatted error for debugging
   */
  getFormattedError(error: ApiError): string {
    return `[${error.code}] ${error.message}${
      error.statusCode ? ` (${error.statusCode})` : ''
    }`;
  }
}
