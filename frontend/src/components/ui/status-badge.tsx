import { Badge, type BadgeProps } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

type StatusVariant = NonNullable<BadgeProps["variant"]>;

const STATUS_VARIANT_MAP: Record<string, StatusVariant> = {
  // Positive / completed states
  COMPLETED: "success",
  CLOSED: "success",
  APPROVED: "success",
  CONVERTED: "success",
  CONFIRMED: "success",
  ACTIVE: "success",
  GOOD: "success",
  // Pending / in-progress / attention states
  NEW: "warning",
  PENDING: "warning",
  UNDER_REVIEW: "warning",
  AWAITING_CUSTOMER_APPROVAL: "warning",
  IN_PROGRESS: "warning",
  ON_HOLD: "warning",
  PARTIALLY_APPROVED: "warning",
  SCHEDULED: "warning",
  ON_LEAVE: "warning",
  // Negative / error states
  CANCELLED: "error",
  REJECTED: "error",
  FAILED: "error",
  DECLINED: "error",
  MISSED: "error",
  EXPIRED: "error",
  VOID: "error",
  DAMAGED: "error",
  DEFECTIVE: "error",
  REFUNDED: "error",
  INACTIVE: "secondary",
  // Neutral / default states
  CREATED: "outline",
  ASSIGNED: "secondary",
  NOT_REQUIRED: "outline",
  CLAIMED: "warning",
};

function formatStatusLabel(status: string): string {
  return status
    .toLowerCase()
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

interface StatusBadgeProps {
  status: string;
  label?: string;
  className?: string;
}

/**
 * Consistent status pill indicator for jobs, requests, parts, payments, and warranties.
 */
export function StatusBadge({ status, label, className }: StatusBadgeProps) {
  const normalized = status.toUpperCase();
  const variant = STATUS_VARIANT_MAP[normalized] ?? "outline";

  return (
    <Badge variant={variant} className={cn("whitespace-nowrap", className)}>
      {label ?? formatStatusLabel(normalized)}
    </Badge>
  );
}
