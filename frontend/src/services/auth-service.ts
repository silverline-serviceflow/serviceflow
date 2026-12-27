import { apiClient, ApiClientError } from "@/services/api-client";

/**
 * Canonical staff role codes defined by docs/api/auth-contract.md.
 */
export type StaffRole = "MANAGER" | "TECHNICIAN" | "FRONT_DESK";

export interface AuthUser {
  user_id: string;
  full_name: string;
  email: string;
  username: string;
  phone?: string | null;
  is_active: boolean;
  roles: StaffRole[];
  created_at: string;
  last_login_at?: string | null;
}

export interface AuthLoginRequest {
  username: string;
  password: string;
}

export interface AuthLoginResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  expires_at: string;
  user: AuthUser;
}

export interface AuthLogoutResponse {
  detail: string;
  revoked: boolean;
}

const TOKEN_STORAGE_KEY = "silverline_access_token";
const USER_STORAGE_KEY = "silverline_auth_user";
const EXPIRES_AT_STORAGE_KEY = "silverline_token_expires_at";

function isBrowser(): boolean {
  return typeof window !== "undefined";
}

export function saveAuthSession(session: AuthLoginResponse): void {
  if (!isBrowser()) {
    return;
  }

  window.sessionStorage.setItem(TOKEN_STORAGE_KEY, session.access_token);
  window.sessionStorage.setItem(USER_STORAGE_KEY, JSON.stringify(session.user));
  window.sessionStorage.setItem(EXPIRES_AT_STORAGE_KEY, session.expires_at);
}

export function getStoredAccessToken(): string | null {
  if (!isBrowser()) {
    return null;
  }

  const expiresAt = window.sessionStorage.getItem(EXPIRES_AT_STORAGE_KEY);
  if (expiresAt && Date.parse(expiresAt) <= Date.now()) {
    clearAuthSession();
    return null;
  }

  return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
}

export function getStoredAuthUser(): AuthUser | null {
  if (!isBrowser()) {
    return null;
  }

  const raw = window.sessionStorage.getItem(USER_STORAGE_KEY);
  if (!raw) {
    return null;
  }

  try {
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function clearAuthSession(): void {
  if (!isBrowser()) {
    return;
  }

  window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  window.sessionStorage.removeItem(USER_STORAGE_KEY);
  window.sessionStorage.removeItem(EXPIRES_AT_STORAGE_KEY);
}

export function getDashboardRouteForRoles(roles: StaffRole[]): string {
  if (roles.includes("MANAGER")) {
    return "/dashboard";
  }
  if (roles.includes("TECHNICIAN")) {
    return "/technician-my-day-mobile";
  }
  if (roles.includes("FRONT_DESK")) {
    return "/front-desk-dashboard";
  }
  return "/dashboard";
}

export function getAuthErrorMessage(error: unknown): string {
  if (error instanceof ApiClientError) {
    switch (error.code) {
      case "INVALID_CREDENTIALS":
        return "Invalid username/email or password. Please check your credentials.";
      case "RATE_LIMIT_EXCEEDED":
        return "Too many sign-in attempts. Please wait a moment and try again.";
      case "ACCOUNT_TEMPORARILY_LOCKED":
        return "This account is temporarily locked due to repeated failed attempts. Please try again later.";
      case "AUTH_BUSY":
      case "AUTH_SERVICE_UNAVAILABLE":
        return "Authentication service is temporarily unavailable. Please try again shortly.";
      case "NETWORK_ERROR":
      case "REQUEST_TIMEOUT":
        return "Unable to reach the server. Please verify the backend API is running.";
      default:
        return error.message;
    }
  }

  return "Sign-in failed. Please try again.";
}

/**
 * Staff authentication API helpers aligned with docs/api/auth-contract.md.
 */
export const authService = {
  login(credentials: AuthLoginRequest) {
    return apiClient.post<AuthLoginResponse, AuthLoginRequest>(
      "/auth/login",
      credentials,
      { cache: "no-store" },
    );
  },
  getCurrentUser(accessToken: string) {
    return apiClient.get<AuthUser>("/auth/me", {
      cache: "no-store",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    });
  },
  logout(accessToken: string) {
    return apiClient.post<AuthLogoutResponse>("/auth/logout", undefined, {
      cache: "no-store",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    });
  },
};
