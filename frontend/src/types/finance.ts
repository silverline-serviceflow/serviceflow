/**
 * Warranty coverage and service-job payment types.
 */

export type WarrantyType = "DEVICE" | "REPAIR" | "SERVICE";

export type WarrantyStatus = "ACTIVE" | "EXPIRED" | "VOID" | "CLAIMED";

export type PaymentMethod = "CASH" | "CARD" | "BANK_TRANSFER" | "OTHER";

export type PaymentStatus =
  | "PENDING"
  | "COMPLETED"
  | "FAILED"
  | "REFUNDED"
  | "VOID";

export interface Warranty {
  warranty_id: string;
  device_id?: string | null;
  service_job_id?: string | null;
  warranty_type: WarrantyType;
  warranty_start: string;
  warranty_end: string;
  terms?: string | null;
  warranty_status: WarrantyStatus;
  created_at: string;
}

export interface Payment {
  payment_id: string;
  job_id: string;
  received_by_user_id: string;
  amount: number;
  payment_method: PaymentMethod;
  payment_status: PaymentStatus;
  transaction_reference?: string | null;
  paid_at?: string | null;
  created_at: string;
}
