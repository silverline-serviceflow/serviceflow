/**
 * Internal customer contact, device, and service history types
 * aligned with backend M4-01, M4-02, and M4-08 API schemas.
 */

export interface Customer {
  customer_id: string;
  customer_code: string;
  full_name: string;
  phone_primary: string;
  phone_secondary?: string | null;
  email?: string | null;
  address_line?: string | null;
  city?: string | null;
  created_at: string;
  updated_at: string;
}

export interface CustomerCreateInput {
  full_name: string;
  phone_primary: string;
  phone_secondary?: string | null;
  email?: string | null;
  address_line?: string | null;
  city?: string | null;
  allow_duplicate_phone?: boolean;
}

export interface CustomerUpdateInput {
  full_name?: string;
  phone_primary?: string;
  phone_secondary?: string | null;
  email?: string | null;
  address_line?: string | null;
  city?: string | null;
  allow_duplicate_phone?: boolean;
}

export interface Device {
  device_id: string;
  customer_id: string;
  device_type: string;
  brand?: string | null;
  model?: string | null;
  serial_imei?: string | null;
  notes?: string | null;
  created_at: string;
}

export interface DeviceCreateInput {
  device_type: string;
  brand?: string | null;
  model?: string | null;
  serial_imei?: string | null;
  notes?: string | null;
}

export interface DeviceUpdateInput {
  device_type?: string;
  brand?: string | null;
  model?: string | null;
  serial_imei?: string | null;
  notes?: string | null;
}

export interface ServiceHistoryRequest {
  request_id: string;
  request_number: string;
  request_status: string;
  customer_id: string;
  device_id?: string | null;
  service_category: string;
  request_channel: string;
  reported_issue: string;
  service_address?: string | null;
  requested_at: string;
}

export interface ServiceHistoryJob {
  job_id: string;
  job_number: string;
  request_id: string;
  job_type: string;
  service_mode: string;
  priority: string;
  current_status: string;
  estimated_cost?: string | null;
  final_cost?: string | null;
  received_at: string;
  target_completion_at?: string | null;
  completed_at?: string | null;
  notes?: string | null;
}

export interface ServiceHistoryEntry {
  request: ServiceHistoryRequest;
  jobs: ServiceHistoryJob[];
}
