export type UserRole = "OWNER_MANAGER" | "TECHNICIAN" | "FRONT_DESK";

export interface NavItem {
  label: string;
  href: string;
  description: string;
  roles: readonly UserRole[];
}

export const DASHBOARD_NAV_ITEMS: readonly NavItem[] = [
  {
    label: "Dashboard",
    href: "/dashboard",
    description: "Operational overview and system connectivity",
    roles: ["OWNER_MANAGER", "TECHNICIAN", "FRONT_DESK"],
  },
  {
    label: "Customers",
    href: "/customers",
    description: "Internal customer records captured during intake",
    roles: ["OWNER_MANAGER", "FRONT_DESK"],
  },
  {
    label: "Service Requests",
    href: "/service-requests",
    description: "Incoming mobile repair and DTV/4G service requests",
    roles: ["OWNER_MANAGER", "FRONT_DESK"],
  },
  {
    label: "Service Jobs",
    href: "/service-jobs",
    description: "Active job cards and repair lifecycle tracking",
    roles: ["OWNER_MANAGER", "TECHNICIAN", "FRONT_DESK"],
  },
  {
    label: "Technicians",
    href: "/technicians",
    description: "Mobile repair and DTV/4G field technician roster",
    roles: ["OWNER_MANAGER", "TECHNICIAN"],
  },
  {
    label: "Appointments",
    href: "/appointments",
    description: "Scheduled service visits and intake slots",
    roles: ["OWNER_MANAGER", "TECHNICIAN", "FRONT_DESK"],
  },
  {
    label: "Inventory",
    href: "/inventory",
    description: "Parts accountability and stock tracking",
    roles: ["OWNER_MANAGER", "TECHNICIAN"],
  },
  {
    label: "Payments",
    href: "/payments",
    description: "Service payment records",
    roles: ["OWNER_MANAGER", "FRONT_DESK"],
  },
  {
    label: "Reports",
    href: "/reports",
    description: "Operational reporting and summaries",
    roles: ["OWNER_MANAGER"],
  },
] as const;

export function getNavItemsForRole(role: UserRole): NavItem[] {
  return DASHBOARD_NAV_ITEMS.filter((item) => item.roles.includes(role));
}

export const USER_ROLE_LABELS: Record<UserRole, string> = {
  OWNER_MANAGER: "Owner / Manager",
  TECHNICIAN: "Technician",
  FRONT_DESK: "Front Desk",
};
