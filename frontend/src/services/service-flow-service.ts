import { apiClient } from "@/services/api-client";
import type { PaginatedResponse } from "@/types/api";
import type {
  DiagnosisCreateInput,
  DiagnosisRecord,
  JobStatus,
  JobStatusHistory,
  JobStatusUpdateInput,
  RequestStatus,
  ReviewableRequestStatus,
  ServiceCategory,
  ServiceJob,
  ServiceJobCreateInput,
  ServiceRequest,
  ServiceRequestCreateInput,
  ServiceRequestStatusResponse,
} from "@/types/service";

export interface ServiceRequestListParams {
  search?: string;
  request_status?: RequestStatus | "";
  service_category?: ServiceCategory | "";
  page?: number;
  page_size?: number;
}

export interface ServiceJobListParams {
  search?: string;
  current_status?: JobStatus | "";
  job_type?: ServiceCategory | "";
  page?: number;
  page_size?: number;
}

function buildQuery(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && String(value).trim() !== "") {
      search.set(key, String(value).trim());
    }
  });
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

function authHeaders(accessToken: string): HeadersInit {
  return { Authorization: `Bearer ${accessToken}` };
}

/**
 * Typed client for M4-03 through M4-06 service requests, job cards,
 * status history, and diagnosis endpoints.
 */
export const serviceFlowService = {
  listRequests(accessToken: string, params: ServiceRequestListParams = {}) {
    const query = buildQuery({
      search: params.search,
      request_status: params.request_status || undefined,
      service_category: params.service_category || undefined,
      page: params.page ?? 1,
      page_size: params.page_size ?? 10,
    });
    return apiClient.get<PaginatedResponse<ServiceRequest>>(
      `/service-requests${query}`,
      {
        cache: "no-store",
        headers: authHeaders(accessToken),
      },
    );
  },

  getRequest(accessToken: string, requestId: string) {
    return apiClient.get<ServiceRequest>(`/service-requests/${requestId}`, {
      cache: "no-store",
      headers: authHeaders(accessToken),
    });
  },

  createRequest(accessToken: string, payload: ServiceRequestCreateInput) {
    return apiClient.post<ServiceRequest>("/service-requests", payload, {
      headers: authHeaders(accessToken),
    });
  },

  reviewRequest(
    accessToken: string,
    requestId: string,
    requestStatus: ReviewableRequestStatus,
  ) {
    return apiClient.patch<ServiceRequestStatusResponse>(
      `/service-requests/${requestId}/status`,
      { request_status: requestStatus },
      { headers: authHeaders(accessToken) },
    );
  },

  createJobFromRequest(
    accessToken: string,
    requestId: string,
    payload: ServiceJobCreateInput,
  ) {
    return apiClient.post<ServiceJob>(
      `/service-requests/${requestId}/jobs`,
      payload,
      { headers: authHeaders(accessToken) },
    );
  },

  listRequestJobs(accessToken: string, requestId: string) {
    return apiClient.get<PaginatedResponse<ServiceJob>>(
      `/service-requests/${requestId}/jobs?page=1&page_size=20`,
      {
        cache: "no-store",
        headers: authHeaders(accessToken),
      },
    );
  },

  listJobs(accessToken: string, params: ServiceJobListParams = {}) {
    const query = buildQuery({
      search: params.search,
      current_status: params.current_status || undefined,
      job_type: params.job_type || undefined,
      page: params.page ?? 1,
      page_size: params.page_size ?? 10,
    });
    return apiClient.get<PaginatedResponse<ServiceJob>>(
      `/service-jobs${query}`,
      {
        cache: "no-store",
        headers: authHeaders(accessToken),
      },
    );
  },

  getJob(accessToken: string, jobId: string) {
    return apiClient.get<ServiceJob>(`/service-jobs/${jobId}`, {
      cache: "no-store",
      headers: authHeaders(accessToken),
    });
  },

  changeJobStatus(
    accessToken: string,
    jobId: string,
    payload: JobStatusUpdateInput,
  ) {
    return apiClient.patch<ServiceJob>(
      `/service-jobs/${jobId}/status`,
      payload,
      { headers: authHeaders(accessToken) },
    );
  },

  listJobStatusHistory(accessToken: string, jobId: string) {
    return apiClient.get<PaginatedResponse<JobStatusHistory>>(
      `/service-jobs/${jobId}/status-history?page=1&page_size=50`,
      {
        cache: "no-store",
        headers: authHeaders(accessToken),
      },
    );
  },

  listDiagnoses(accessToken: string, jobId: string) {
    return apiClient.get<PaginatedResponse<DiagnosisRecord>>(
      `/service-jobs/${jobId}/diagnosis?page=1&page_size=20`,
      {
        cache: "no-store",
        headers: authHeaders(accessToken),
      },
    );
  },

  createDiagnosis(
    accessToken: string,
    jobId: string,
    payload: DiagnosisCreateInput,
  ) {
    return apiClient.post<DiagnosisRecord>(
      `/service-jobs/${jobId}/diagnosis`,
      payload,
      { headers: authHeaders(accessToken) },
    );
  },
};
