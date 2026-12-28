"use client";

import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Info,
  X,
} from "lucide-react";

import { cn } from "@/lib/utils";

export type StatusAlertVariant = "success" | "error" | "warning" | "info";

interface StatusAlertProps {
  variant?: StatusAlertVariant;
  title?: string;
  message: string;
  onDismiss?: () => void;
  className?: string;
}

const VARIANT_CONFIG: Record<
  StatusAlertVariant,
  {
    container: string;
    Icon: typeof Info;
    role: "alert" | "status";
  }
> = {
  success: {
    container: "border-emerald-200 bg-emerald-50 text-emerald-900",
    Icon: CheckCircle2,
    role: "status",
  },
  error: {
    container: "border-red-200 bg-red-50 text-red-900",
    Icon: AlertCircle,
    role: "alert",
  },
  warning: {
    container: "border-amber-200 bg-amber-50 text-amber-900",
    Icon: AlertTriangle,
    role: "status",
  },
  info: {
    container: "border-sky-200 bg-sky-50 text-sky-900",
    Icon: Info,
    role: "status",
  },
};

/**
 * Reusable inline status banner for success, error, warning, and info feedback.
 */
export function StatusAlert({
  variant = "info",
  title,
  message,
  onDismiss,
  className,
}: StatusAlertProps) {
  const { container, Icon, role } = VARIANT_CONFIG[variant];

  return (
    <div
      role={role}
      className={cn(
        "flex items-start justify-between gap-3 rounded-lg border px-4 py-3 text-sm",
        container,
        className,
      )}
    >
      <div className="flex items-start gap-2.5">
        <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <div className="space-y-0.5">
          {title ? <p className="font-medium leading-tight">{title}</p> : null}
          <p className="text-xs opacity-90">{message}</p>
        </div>
      </div>

      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss message"
          className="rounded p-0.5 opacity-70 transition-opacity hover:opacity-100"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      ) : null}
    </div>
  );
}
