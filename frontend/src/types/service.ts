/**
 * Service request, job card, status history, and diagnosis types.
 */

export type ServiceCategory =
  | "MOBILE_REPAIR"
  | "DTV_INSTALLATION"
  | "DTV_REPAIR"
  | "FOUR_G_INSTALLATION"
  | "FOUR_G_REPAIR"
  | "OTHER";

export type RequestChannel = "WALK_IN" | "PHONE" | "OTHER";

export type ServiceRequestStatus =
  | "NEW"
  | "UNDER_REVIEW"
  | "CONVERTED"
  | "CANCELLED"
  | "REJECTED";

export type ServiceMode = "IN_STORE" | "ON_SITE";

export type JobPriority = "LOW" | "NORMAL" | "HIGH" | "URGENT";

export type JobStatus =
  | "CREATED"
  | "AWAITING_CUSTOMER_APPROVAL"
  | "APPROVED"
  | "ASSIGNED"
  | "IN_PROGRESS"
  | "ON_HOLD"
  | "COMPLETED"
  | "CANCELLED"
  | "CLOSED";

export interface ServiceRequest {
  request_id: string;
  request_number: string;
  customer_id: string;
  device_id?: string | null;
  created_by_user_id: string;
  service_category: ServiceCategory;
  request_channel: RequestChannel;
  reported_issue: string;
  service_address?: string | null;
  requested_at: string;
  request_status: ServiceRequestStatus;
}

export interface ServiceJob {
  job_id: string;
  job_number: string;
  request_id: string;
  created_by_user_id: string;
  job_type: ServiceCategory;
  service_mode: ServiceMode;
  priority: JobPriority;
  current_status: JobStatus;
  estimated_cost?: number | null;
  final_cost?: number | null;
  received_at: string;
  target_completion_at?: string | null;
  completed_at?: string | null;
  notes?: string | null;
}

export interface JobStatusHistory {
  history_id: string;
  job_id: string;
  changed_by_user_id: string;
  previous_status?: JobStatus | null;
  new_status: JobStatus;
  change_note?: string | null;
  changed_at: string;
}

export interface Diagnosis {
  diagnosis_id: string;
  job_id: string;
  technician_id: string;
  findings: string;
  recommended_action?: string | null;
  work_performed?: string | null;
  notes?: string | null;
  diagnosed_at: string;
}
