/**
 * Parts catalogue, stock locations/balances, and parts accountability types.
 */

export type StockLocationType = "SHOP" | "TECHNICIAN_CUSTODY" | "DAMAGED_HOLD";

export type PartRequestStatus =
  | "PENDING"
  | "APPROVED"
  | "PARTIALLY_APPROVED"
  | "REJECTED"
  | "CANCELLED";

export type PartRequestItemStatus =
  | "PENDING"
  | "APPROVED"
  | "PARTIALLY_APPROVED"
  | "REJECTED";

export type PartReturnCondition = "GOOD" | "DAMAGED" | "DEFECTIVE";

export type StockMovementType =
  | "RECEIPT"
  | "ISSUE"
  | "CONSUMPTION"
  | "RETURN"
  | "TRANSFER"
  | "DAMAGE"
  | "ADJUSTMENT";

export interface Part {
  part_id: string;
  sku: string;
  part_name: string;
  description?: string | null;
  unit_of_measure: string;
  reorder_level: number;
  is_active: boolean;
  created_at: string;
}

export interface StockLocation {
  stock_location_id: string;
  technician_id?: string | null;
  location_name: string;
  location_type: StockLocationType;
  is_active: boolean;
}

export interface StockBalance {
  part_id: string;
  stock_location_id: string;
  quantity_on_hand: number;
  updated_at: string;
}

export interface PartRequest {
  part_request_id: string;
  job_id: string;
  requested_by_technician_id: string;
  reviewed_by_user_id?: string | null;
  request_status: PartRequestStatus;
  requested_at: string;
  reviewed_at?: string | null;
  review_note?: string | null;
}

export interface PartRequestItem {
  request_item_id: string;
  part_request_id: string;
  part_id: string;
  requested_quantity: number;
  approved_quantity: number;
  item_status: PartRequestItemStatus;
  notes?: string | null;
}

export interface PartIssue {
  part_issue_id: string;
  part_request_id: string;
  issued_to_technician_id: string;
  source_location_id: string;
  destination_location_id: string;
  issued_by_user_id: string;
  issued_at: string;
  notes?: string | null;
}

export interface PartIssueItem {
  issue_item_id: string;
  part_issue_id: string;
  request_item_id: string;
  issued_quantity: number;
}

export interface PartConsumption {
  consumption_id: string;
  issue_item_id: string;
  consumed_by_technician_id: string;
  recorded_by_user_id: string;
  consumed_quantity: number;
  consumed_at: string;
  notes?: string | null;
}

export interface PartReturn {
  part_return_id: string;
  part_issue_id: string;
  returned_by_technician_id: string;
  received_by_user_id: string;
  returned_at: string;
  notes?: string | null;
}

export interface PartReturnItem {
  return_item_id: string;
  part_return_id: string;
  issue_item_id: string;
  returned_quantity: number;
  item_condition: PartReturnCondition;
  notes?: string | null;
}

export interface StockMovement {
  movement_id: string;
  part_id: string;
  from_location_id?: string | null;
  to_location_id?: string | null;
  related_job_id?: string | null;
  issue_item_id?: string | null;
  consumption_id?: string | null;
  return_item_id?: string | null;
  performed_by_user_id: string;
  movement_type: StockMovementType;
  quantity: number;
  reference_note?: string | null;
  created_at: string;
}
