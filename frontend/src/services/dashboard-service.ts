import { apiClient } from "@/services/api-client";

export interface DateRangeFilter {
  date_from?: string | null;
  date_to?: string | null;
}

export interface DashboardPaginationParams extends DateRangeFilter {
  page?: number;
  page_size?: number;
}

export interface PaginatedList<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ManagerDashboardResponse {
  data_source: "mock" | "database";
  generated_at: string;
  date_range: DateRangeFilter;
  job_summary: {
    open_jobs: number;
    overdue_jobs: number;
    in_progress_jobs: number;
    completed_jobs_in_range: number;
  };
  pending_approvals: {
    pending_part_requests: number;
  };
  technician_workload: Array<{
    technician_name: string;
    active_job_count: number;
  }>;
  inventory_alerts: {
    low_stock_parts_count: number;
    technicians_with_outstanding_custody: number;
  };
  payment_summary: {
    total_collected_amount: string;
    outstanding_balance_amount: string;
  };
}

export interface TechnicianAssignedJobItem {
  job_number: string;
  job_type: string;
  service_mode: string;
  priority: string;
  current_status: string;
  target_completion_at?: string | null;
}

export interface TechnicianAppointmentItem {
  job_number: string;
  scheduled_start: string;
  scheduled_end: string;
  visit_status: string;
  customer_confirmation_status: string;
}

export interface TechnicianCustodyItem {
  sku: string;
  part_name: string;
  job_number: string;
  issued_quantity: string;
  consumed_quantity: string;
  returned_quantity: string;
  outstanding_quantity: string;
}

export interface TechnicianDashboardResponse {
  data_source: "mock" | "database";
  generated_at: string;
  date_range: DateRangeFilter;
  technician_user_id: string;
  assigned_jobs_count: number;
  upcoming_appointments_count: number;
  outstanding_custody_items_count: number;
  assigned_jobs: PaginatedList<TechnicianAssignedJobItem>;
  upcoming_appointments: TechnicianAppointmentItem[];
  outstanding_parts_custody: TechnicianCustodyItem[];
}

export interface FrontDeskRequestItem {
  request_number: string;
  customer_name: string;
  service_category: string;
  request_channel: string;
  request_status: string;
  requested_at: string;
}

export interface FrontDeskDashboardResponse {
  data_source: "mock" | "database";
  generated_at: string;
  date_range: DateRangeFilter;
  intake_summary: {
    new_requests_count: number;
    under_review_requests_count: number;
    active_jobs_count: number;
    pending_payments_count: number;
  };
  recent_service_requests: PaginatedList<FrontDeskRequestItem>;
}

function buildQuery(params?: DashboardPaginationParams): string {
  if (!params) {
    return "";
  }
  const search = new URLSearchParams();
  if (params.date_from) search.set("date_from", params.date_from);
  if (params.date_to) search.set("date_to", params.date_to);
  if (params.page !== undefined) search.set("page", String(params.page));
  if (params.page_size !== undefined) search.set("page_size", String(params.page_size));
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

/**
 * Role-specific dashboard API client aligned with docs/api/dashboard-reporting-contract.md.
 */
export const dashboardService = {
  getManagerDashboard(accessToken: string, params?: DateRangeFilter) {
    return apiClient.get<ManagerDashboardResponse>(
      `/dashboards/manager${buildQuery(params)}`,
      {
        cache: "no-store",
        headers: { Authorization: `Bearer ${accessToken}` },
      },
    );
  },
  getTechnicianDashboard(accessToken: string, params?: DashboardPaginationParams) {
    return apiClient.get<TechnicianDashboardResponse>(
      `/dashboards/technician${buildQuery(params)}`,
      {
        cache: "no-store",
        headers: { Authorization: `Bearer ${accessToken}` },
      },
    );
  },
  getFrontDeskDashboard(accessToken: string, params?: DashboardPaginationParams) {
    return apiClient.get<FrontDeskDashboardResponse>(
      `/dashboards/front-desk${buildQuery(params)}`,
      {
        cache: "no-store",
        headers: { Authorization: `Bearer ${accessToken}` },
      },
    );
  },
};
