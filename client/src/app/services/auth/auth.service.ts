import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { BehaviorSubject, Observable, throwError } from 'rxjs';
import { tap, catchError } from 'rxjs/operators';
import { environment } from '@env/environment';
import { ApiResponse } from '@app/models/core/APIResponse';

interface LoginTokens {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface RegisterPayload {
  name: string;
  surname1: string;
  surname2?: string;
  dni: string;
  email: string;
  telephone?: number;
  password: string;
}
@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private readonly apiUrl = environment.apiUrl;
  private readonly tokenKey = 'auth_token';
  private readonly refreshTokenKey = 'refresh_token';
  private readonly tokenTypeKey = 'token_type';
  private readonly lastActivityKey = 'auth_last_activity';
  private readonly viewAsUserKey = 'view_as_user';
  private readonly idleTimeoutMs = 7 * 24 * 60 * 60 * 1000; // 7 days matching typical refresh token
  private readonly minActivityWriteIntervalMs = 30 * 1000;
  private lastActivityWriteAt = 0;

  // Observable to track the "view as user" mode for administrators
  private viewAsUserSubject = new BehaviorSubject<boolean>(this.isViewAsUser());
  public viewAsUser$ = this.viewAsUserSubject.asObservable();

  // Observable to track login state
  private isLoggedInSubject = new BehaviorSubject<boolean>(this.hasToken());
  public isLoggedIn$ = this.isLoggedInSubject.asObservable();

  constructor(private http: HttpClient) {}

  login(credentials: { email: string; password: string }): Observable<ApiResponse<LoginTokens>> {
    return this.http.post<ApiResponse<LoginTokens>>(`${this.apiUrl}/auth/login`, credentials).pipe(
      tap((res) => {
        const accessToken= res.response.access_token;
        const refreshToken= res.response.refresh_token;
        const tokenType= res.response.token_type;
        if (accessToken) {
          localStorage.setItem(this.tokenKey, accessToken);
          if (refreshToken) {
            localStorage.setItem(this.refreshTokenKey, refreshToken);
          }
          if(tokenType){
            localStorage.setItem(this.tokenTypeKey, tokenType);
          }
          this.updateLastActivity(true);
          this.setViewAsUser(false);
          this.isLoggedInSubject.next(true);
        }
      }),
      catchError((error) => {
        console.error('Login failed', error);
        return throwError(() => error);
      })
    );
  }

  register(payload: RegisterPayload): Observable<ApiResponse<unknown>> {
    return this.http.post<ApiResponse<unknown>>(`${this.apiUrl}/auth/register`, payload);
  }

  changePassword(currentPassword: string, newPassword: string): Observable<ApiResponse<unknown>> {
    return this.http.post<ApiResponse<unknown>>(`${this.apiUrl}/auth/change-password`, {
      current_password: currentPassword,
      new_password: newPassword,
    });
  }

  logout(): void {
    this.clearSessionTokens();
    this.isLoggedInSubject.next(false);
  }

  hasToken(): boolean {
    const hasAccessToken = !!localStorage.getItem(this.tokenKey);
    if (!hasAccessToken) {
      return false;
    }

    if (this.isSessionExpiredByInactivity()) {
      this.clearSessionTokens();
      this.isLoggedInSubject.next(false);
      return false;
    }

    return true;
  }

  registerUserActivity(): void {
    if (!localStorage.getItem(this.tokenKey)) {
      return;
    }
    this.updateLastActivity();
  }

  isSessionExpiredByInactivity(): boolean {
    const lastActivity = localStorage.getItem(this.lastActivityKey);
    if (!lastActivity) {
      return false;
    }

    const lastActivityTs = Number(lastActivity);
    if (!Number.isFinite(lastActivityTs)) {
      return false;
    }

    return Date.now() - lastActivityTs >= this.idleTimeoutMs;
  }

  refreshToken(): Observable<ApiResponse<LoginTokens>> {
    if (this.isSessionExpiredByInactivity()) {
      this.clearSessionTokens();
      this.isLoggedInSubject.next(false);
      return throwError(() => new Error('Session expired by inactivity'));
    }

    const refreshToken = localStorage.getItem(this.refreshTokenKey);
    
    if (!refreshToken) {
      return throwError(() => new Error('No refresh token available'));
    }

    const headers = new HttpHeaders({
      'Authorization': `Bearer ${refreshToken}`
    });

    return this.http.post<ApiResponse<LoginTokens>>(`${this.apiUrl}/auth/refresh`, {}, { headers }).pipe(
      tap((res) => {
        const accessToken = res.response?.access_token;
        const newRefreshToken = res.response?.refresh_token;
        
        if (accessToken) {
          localStorage.setItem(this.tokenKey, accessToken);
          if (newRefreshToken) {
             localStorage.setItem(this.refreshTokenKey, newRefreshToken);
          }
          this.updateLastActivity(true);
          this.isLoggedInSubject.next(true);
        }
      })
    );
  }

  private updateLastActivity(forceWrite = false): void {
    const now = Date.now();
    if (!forceWrite && now - this.lastActivityWriteAt < this.minActivityWriteIntervalMs) {
      return;
    }

    localStorage.setItem(this.lastActivityKey, String(now));
    this.lastActivityWriteAt = now;
  }

  private clearSessionTokens(): void {
    localStorage.removeItem(this.tokenKey);
    localStorage.removeItem(this.refreshTokenKey);
    localStorage.removeItem(this.tokenTypeKey);
    localStorage.removeItem(this.lastActivityKey);
    localStorage.removeItem(this.viewAsUserKey);
    this.viewAsUserSubject.next(false);
  }

  getUserId(): number | null {
    const token = localStorage.getItem('auth_token');
    if (!token) return null;
    try {
      const payload = JSON.parse(atob(token.split('.')[1]));
      return payload.sub ?? payload.user_id ?? null;
    } catch {
      return null;
    }
  }

  getUserEmail(): string | null {
    const token = localStorage.getItem('auth_token');
    if (!token) return null;
    try {
      const payload = JSON.parse(atob(token.split('.')[1]));
      return payload.email ?? null;
    } catch {
      return null;
    }
  }

  /** Role stored in the token, regardless of the "view as user" mode. */
  getRealRole(): string | null {
    const token = localStorage.getItem('auth_token');
    if (!token) return null;
    try {
      const payload = JSON.parse(atob(token.split('.')[1]));
      return payload.role ?? null;
    } catch {
      return null;
    }
  }

  /** Effective role: administrators see themselves as users while "view as user" is active. */
  getUserRole(): string | null {
    return this.isViewAsUser() ? 'user' : this.getRealRole();
  }

  isAdmin(): boolean {
    return this.getUserRole() === 'administrator';
  }

  /** True when an administrator is previewing the app with a regular user's permissions. */
  isViewAsUser(): boolean {
    return this.getRealRole() === 'administrator'
      && localStorage.getItem(this.viewAsUserKey) === 'true';
  }

  /** Only administrators can toggle the "view as user" preview. */
  setViewAsUser(enabled: boolean): void {
    if (enabled && this.getRealRole() !== 'administrator') {
      return;
    }
    if (enabled) {
      localStorage.setItem(this.viewAsUserKey, 'true');
    } else {
      localStorage.removeItem(this.viewAsUserKey);
    }
    this.viewAsUserSubject.next(enabled);
  }
}
