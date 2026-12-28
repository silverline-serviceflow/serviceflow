/**
 * Internal customer contact and device types aligned with `customer` and `device`.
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
  phone_secondary?: string;
  email?: string;
  address_line?: string;
  city?: string;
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
  customer_id: string;
  device_type: string;
  brand?: string;
  model?: string;
  serial_imei?: string;
  notes?: string;
}
