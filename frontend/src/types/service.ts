/**
 * Service request, job card, status history, diagnosis, and handover types
 * aligned with backend M4-03 through M4-08 API schemas.
 */

export type ServiceCategory =
  | "MOBILE_REPAIR"
  | "DTV_INSTALLATION"
  | "DTV_REPAIR"
  | "FOUR_G_INSTALLATION"
  | "FOUR_G_REPAIR"
  | "OTHER";

export type RequestChannel = "WALK_IN" | "PHONE" | "OTHER";

export type RequestStatus =
  | "NEW"
  | "UNDER_REVIEW"
  | "CONVERTED"
  | "CANCELLED"
  | "REJECTED";

export type ReviewableRequestStatus = "UNDER_REVIEW" | "REJECTED" | "CANCELLED";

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

export const SERVICE_CATEGORIES: readonly ServiceCategory[] = [
  "MOBILE_REPAIR",
  "DTV_INSTALLATION",
  "DTV_REPAIR",
  "FOUR_G_INSTALLATION",
  "FOUR_G_REPAIR",
  "OTHER",
];

export const REQUEST_CHANNELS: readonly RequestChannel[] = [
  "WALK_IN",
  "PHONE",
  "OTHER",
];

export const REQUEST_STATUSES: readonly RequestStatus[] = [
  "NEW",
  "UNDER_REVIEW",
  "CONVERTED",
  "CANCELLED",
  "REJECTED",
];

export const SERVICE_MODES: readonly ServiceMode[] = ["IN_STORE", "ON_SITE"];

export const JOB_PRIORITIES: readonly JobPriority[] = [
  "LOW",
  "NORMAL",
  "HIGH",
  "URGENT",
];

export const JOB_STATUSES: readonly JobStatus[] = [
  "CREATED",
  "AWAITING_CUSTOMER_APPROVAL",
  "APPROVED",
  "ASSIGNED",
  "IN_PROGRESS",
  "ON_HOLD",
  "COMPLETED",
  "CANCELLED",
  "CLOSED",
];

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
  request_status: RequestStatus;
  requested_at: string;
}

export interface ServiceRequestStatusResponse {
  request_id: string;
  request_number: string;
  request_status: RequestStatus;
}

export interface ServiceRequestCreateInput {
  customer_id: string;
  device_id?: string | null;
  service_category: ServiceCategory;
  request_channel: RequestChannel;
  reported_issue: string;
  service_address?: string | null;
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
  estimated_cost?: string | null;
  final_cost?: string | null;
  received_at: string;
  target_completion_at?: string | null;
  completed_at?: string | null;
  notes?: string | null;
}

export interface ServiceJobCreateInput {
  job_type: ServiceCategory;
  service_mode: ServiceMode;
  priority: JobPriority;
  estimated_cost?: number | string | null;
  target_completion_at?: string | null;
  notes?: string | null;
}

export interface JobStatusUpdateInput {
  new_status: JobStatus;
  change_note?: string | null;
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

export interface DiagnosisRecord {
  diagnosis_id: string;
  job_id: string;
  technician_id: string;
  findings: string;
  recommended_action?: string | null;
  work_performed?: string | null;
  notes?: string | null;
  diagnosed_at: string;
}

export interface DiagnosisCreateInput {
  findings: string;
  recommended_action?: string | null;
  work_performed?: string | null;
  notes?: string | null;
}
