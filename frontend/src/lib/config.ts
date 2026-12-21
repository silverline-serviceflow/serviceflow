/**
 * Centralized frontend runtime configuration.
 * Never store secrets in NEXT_PUBLIC_* environment variables.
 */

const DEFAULT_API_BASE_URL = "http://localhost:8000/api/v1";

function normalizeBaseUrl(rawUrl: string): string {
  return rawUrl.trim().replace(/\/+$/, "");
}

export const API_BASE_URL = normalizeBaseUrl(
  process.env.NEXT_PUBLIC_API_BASE_URL ?? DEFAULT_API_BASE_URL,
);

/**
 * Derives the backend origin (e.g. http://localhost:8000) from API_BASE_URL
 * so root-level probes like /health/live and /health/ready can be called without
 * hardcoding the host in multiple places.
 */
export function getBackendOrigin(): string {
  try {
    const parsed = new URL(API_BASE_URL);
    return parsed.origin;
  } catch {
    return API_BASE_URL.replace(/\/api\/v\d+$/, "");
  }
}

export const APP_NAME = "Silverline ServiceFlow";
export const APP_DESCRIPTION =
  "Internal staff-only service management and parts accountability system.";
