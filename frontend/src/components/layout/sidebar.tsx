"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  CalendarClock,
  ClipboardList,
  CreditCard,
  LayoutDashboard,
  Package,
  Users,
  UserCog,
  Wrench,
  X,
  type LucideIcon,
} from "lucide-react";

import {
  getNavItemsForRole,
  USER_ROLE_LABELS,
  type UserRole,
} from "@/constants/navigation";
import { APP_NAME } from "@/lib/config";
import { cn } from "@/lib/utils";

const NAV_ICON_MAP: Record<string, LucideIcon> = {
  "/dashboard": LayoutDashboard,
  "/customers": Users,
  "/service-requests": ClipboardList,
  "/service-jobs": Wrench,
  "/technicians": UserCog,
  "/appointments": CalendarClock,
  "/inventory": Package,
  "/payments": CreditCard,
  "/reports": BarChart3,
};

interface SidebarProps {
  role?: UserRole;
  className?: string;
  onNavigate?: () => void;
  showCloseButton?: boolean;
}

export function Sidebar({
  role = "OWNER_MANAGER",
  className,
  onNavigate,
  showCloseButton = false,
}: SidebarProps) {
  const pathname = usePathname();
  const navItems = getNavItemsForRole(role);

  return (
    <aside
      className={cn(
        "flex w-64 shrink-0 flex-col border-r border-border bg-card",
        className,
      )}
    >
      <div className="flex h-16 items-center justify-between gap-2.5 border-b border-border px-5">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <Wrench className="h-4 w-4" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold">{APP_NAME}</p>
            <p className="truncate text-xs text-muted-foreground">
              Internal Staff Portal
            </p>
          </div>
        </div>

        {showCloseButton && onNavigate ? (
          <button
            type="button"
            onClick={onNavigate}
            aria-label="Close navigation menu"
            className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground md:hidden"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        ) : null}
      </div>

      <nav
        aria-label="Primary navigation"
        className="flex-1 space-y-1 overflow-y-auto p-3"
      >
        {navItems.map((item) => {
          const isActive =
            pathname === item.href || pathname.startsWith(`${item.href}/`);
          const Icon = NAV_ICON_MAP[item.href] ?? LayoutDashboard;

          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              className={cn(
                "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                isActive
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span className="truncate">{item.label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-border p-4 text-xs text-muted-foreground">
        <p className="font-medium text-foreground">{USER_ROLE_LABELS[role]}</p>
        <p className="mt-0.5">Role-aware menu · API RBAC enforced</p>
      </div>
    </aside>
  );
}
