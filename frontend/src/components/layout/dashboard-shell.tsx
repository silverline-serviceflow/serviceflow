"use client";

import { useEffect, useState } from "react";

import { Sidebar } from "@/components/layout/sidebar";
import { Topbar } from "@/components/layout/topbar";
import type { UserRole } from "@/constants/navigation";

const DEV_USER_NAMES: Record<UserRole, string> = {
  OWNER_MANAGER: "Nimasha Gayathri",
  TECHNICIAN: "Field Technician",
  FRONT_DESK: "Front Desk Staff",
};

/**
 * Shared responsive dashboard shell managing desktop sidebar, mobile drawer,
 * and temporary development role identity until M2-03 auth integration lands.
 */
export function DashboardShell({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [activeRole, setActiveRole] = useState<UserRole>("OWNER_MANAGER");

  useEffect(() => {
    if (!isMobileMenuOpen) {
      return;
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setIsMobileMenuOpen(false);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isMobileMenuOpen]);

  return (
    <div className="flex min-h-screen">
      {/* Desktop sidebar */}
      <Sidebar role={activeRole} className="hidden md:flex" />

      {/* Mobile slide-over navigation */}
      {isMobileMenuOpen ? (
        <div
          className="fixed inset-0 z-50 flex md:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation"
        >
          <div
            className="fixed inset-0 bg-foreground/40"
            onClick={() => setIsMobileMenuOpen(false)}
            aria-hidden="true"
          />
          <Sidebar
            role={activeRole}
            className="relative z-10 h-full shadow-lg"
            onNavigate={() => setIsMobileMenuOpen(false)}
            showCloseButton
          />
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar
          role={activeRole}
          onRoleChange={setActiveRole}
          userName={DEV_USER_NAMES[activeRole]}
          onOpenMobileMenu={() => setIsMobileMenuOpen(true)}
        />
        <main className="flex-1 p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}
