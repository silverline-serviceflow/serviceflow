/**
 * Shared API response and error types used across the frontend.
 */

export interface ApiErrorDetail {
  detail: string;
  code?: string;
}

export interface ApiInfoResponse {
  name: string;
  version: string;
  api_version: string;
  status: string;
  environment?: string;
}

export interface HealthLiveResponse {
  status: "ok";
  service: string;
}

export interface HealthReadyResponse {
  status: "ready" | "degraded";
  database: "connected" | "unavailable";
  message?: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
