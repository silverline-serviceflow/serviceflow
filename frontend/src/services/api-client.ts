import { API_BASE_URL, getBackendOrigin } from "@/lib/config";
import type {
  ApiErrorDetail,
  ApiInfoResponse,
  HealthLiveResponse,
  HealthReadyResponse,
} from "@/types/api";

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface ApiRequestOptions<TBody = unknown>
  extends Omit<RequestInit, "body" | "method"> {
  body?: TBody;
  baseUrl?: string;
  timeoutMs?: number;
}

const DEFAULT_TIMEOUT_MS = 10_000;

/**
 * Structured error thrown for HTTP failures, network failures, or timeouts.
 */
export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: unknown;

  constructor(
    message: string,
    status: number,
    code = "API_ERROR",
    details?: unknown,
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function buildUrl(path: string, baseUrl: string): string {
  const normalizedBase = baseUrl.replace(/\/+$/, "");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${normalizedBase}${normalizedPath}`;
}

function extractErrorMessage(payload: unknown, fallback: string): string {
  if (typeof payload === "object" && payload !== null) {
    const maybeDetail = (payload as Partial<ApiErrorDetail>).detail;
    if (typeof maybeDetail === "string" && maybeDetail.trim().length > 0) {
      return maybeDetail;
    }
  }
  return fallback;
}

async function parseResponseBody(response: Response): Promise<unknown> {
  if (response.status === 204) {
    return undefined;
  }

  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    try {
      return await response.json();
    } catch {
      return undefined;
    }
  }

  try {
    const text = await response.text();
    return text.length > 0 ? text : undefined;
  } catch {
    return undefined;
  }
}

async function request<TResponse, TBody = unknown>(
  method: HttpMethod,
  path: string,
  options: ApiRequestOptions<TBody> = {},
): Promise<TResponse> {
  const {
    body,
    baseUrl = API_BASE_URL,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    headers: customHeaders,
    signal: externalSignal,
    ...restOptions
  } = options;

  const url = buildUrl(path, baseUrl);
  const headers = new Headers(customHeaders);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  let serializedBody: BodyInit | undefined;
  if (body !== undefined) {
    if (!headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    serializedBody = JSON.stringify(body);
  }

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  try {
    const response = await fetch(url, {
      ...restOptions,
      method,
      headers,
      body: serializedBody,
      signal: controller.signal,
    });

    const payload = await parseResponseBody(response);

    if (!response.ok) {
      const message = extractErrorMessage(
        payload,
        `Request failed with HTTP ${response.status} ${response.statusText}`.trim(),
      );
      const code =
        typeof payload === "object" &&
        payload !== null &&
        typeof (payload as Partial<ApiErrorDetail>).code === "string"
          ? ((payload as Partial<ApiErrorDetail>).code as string)
          : `HTTP_${response.status}`;

      throw new ApiClientError(message, response.status, code, payload);
    }

    return payload as TResponse;
  } catch (error) {
    if (error instanceof ApiClientError) {
      throw error;
    }

    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiClientError(
        `Request to ${url} timed out after ${timeoutMs}ms.`,
        0,
        "REQUEST_TIMEOUT",
      );
    }

    const message =
      error instanceof Error
        ? `Unable to reach the backend API: ${error.message}`
        : "Unable to reach the backend API.";
    throw new ApiClientError(message, 0, "NETWORK_ERROR");
  } finally {
    clearTimeout(timeoutId);
    if (externalSignal) {
      externalSignal.removeEventListener("abort", onExternalAbort);
    }
  }
}

/**
 * Centralized HTTP client compatible with both Server and Client Components.
 */
export const apiClient = {
  get<TResponse>(path: string, options?: ApiRequestOptions<never>) {
    return request<TResponse>("GET", path, options);
  },
  post<TResponse, TBody = unknown>(
    path: string,
    body?: TBody,
    options?: Omit<ApiRequestOptions<TBody>, "body">,
  ) {
    return request<TResponse, TBody>("POST", path, { ...options, body });
  },
  put<TResponse, TBody = unknown>(
    path: string,
    body?: TBody,
    options?: Omit<ApiRequestOptions<TBody>, "body">,
  ) {
    return request<TResponse, TBody>("PUT", path, { ...options, body });
  },
  patch<TResponse, TBody = unknown>(
    path: string,
    body?: TBody,
    options?: Omit<ApiRequestOptions<TBody>, "body">,
  ) {
    return request<TResponse, TBody>("PATCH", path, { ...options, body });
  },
  delete<TResponse>(path: string, options?: ApiRequestOptions<never>) {
    return request<TResponse>("DELETE", path, options);
  },
};

/**
 * Connectivity helpers for verifying FastAPI endpoints without duplicating URL logic.
 */
export const healthService = {
  getApiInfo() {
    return apiClient.get<ApiInfoResponse>("/", { cache: "no-store" });
  },
  getLiveness() {
    return apiClient.get<HealthLiveResponse>("/health/live", {
      baseUrl: getBackendOrigin(),
      cache: "no-store",
    });
  },
  getReadiness() {
    return apiClient.get<HealthReadyResponse>("/health/ready", {
      baseUrl: getBackendOrigin(),
      cache: "no-store",
    });
  },
};
