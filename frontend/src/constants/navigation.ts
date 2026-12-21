export type UserRole = "OWNER_MANAGER" | "TECHNICIAN" | "FRONT_DESK";

export interface NavItem {
  label: string;
  href: string;
  description: string;
}

export const DASHBOARD_NAV_ITEMS: readonly NavItem[] = [
  {
    label: "Dashboard",
    href: "/dashboard",
    description: "Operational overview and system connectivity",
  },
  {
    label: "Customers",
    href: "/customers",
    description: "Internal customer records captured during intake",
  },
  {
    label: "Service Requests",
    href: "/service-requests",
    description: "Incoming mobile repair and DTV/4G service requests",
  },
  {
    label: "Service Jobs",
    href: "/service-jobs",
    description: "Active job cards and repair lifecycle tracking",
  },
  {
    label: "Technicians",
    href: "/technicians",
    description: "Mobile repair and DTV/4G field technician roster",
  },
  {
    label: "Appointments",
    href: "/appointments",
    description: "Scheduled service visits and intake slots",
  },
  {
    label: "Inventory",
    href: "/inventory",
    description: "Parts accountability and stock tracking",
  },
  {
    label: "Payments",
    href: "/payments",
    description: "Service payment records",
  },
  {
    label: "Reports",
    href: "/reports",
    description: "Operational reporting and summaries",
  },
] as const;

export const USER_ROLE_LABELS: Record<UserRole, string> = {
  OWNER_MANAGER: "Owner / Manager",
  TECHNICIAN: "Technician",
  FRONT_DESK: "Front Desk",
};
