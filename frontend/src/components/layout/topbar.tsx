"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { LogOut, Menu } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/select";
import { USER_ROLE_LABELS, type UserRole } from "@/constants/navigation";
import { APP_NAME } from "@/lib/config";
import {
  authService,
  clearAuthSession,
  getStoredAccessToken,
} from "@/services/auth-service";

interface TopbarProps {
  role?: UserRole;
  onRoleChange?: (role: UserRole) => void;
  userName?: string;
  onOpenMobileMenu?: () => void;
}

function getInitials(name: string): string {
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join("");
}

export function Topbar({
  role = "OWNER_MANAGER",
  onRoleChange,
  userName = "Staff User",
  onOpenMobileMenu,
}: TopbarProps) {
  const router = useRouter();

  async function handleLogout() {
    const token = getStoredAccessToken();

    try {
      if (token) {
        await authService.logout(token);
      }
    } catch {
      // Continue with local logout if the API fails.
    } finally {
      clearAuthSession();
      router.replace("/login");
    }
  }
  return (
    <header className="flex h-16 items-center justify-between gap-3 border-b border-border bg-card px-4 sm:px-6">
      <div className="flex items-center gap-3">
        {onOpenMobileMenu ? (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            aria-label="Open navigation menu"
            className="rounded-md p-2 text-muted-foreground hover:bg-muted hover:text-foreground md:hidden"
          >
            <Menu className="h-5 w-5" aria-hidden="true" />
          </button>
        ) : null}
        <Link href="/dashboard" className="text-sm font-semibold md:hidden">
          {APP_NAME}
        </Link>
        <Badge variant="outline" className="hidden sm:inline-flex">
          Internal Staff Only
        </Badge>
      </div>

      <div className="flex items-center gap-3">
        {onRoleChange ? (
          <div className="hidden items-center gap-2 lg:flex">
            <span className="text-xs text-muted-foreground">Preview role:</span>
            <Select
              aria-label="Preview staff role"
              value={role}
              onChange={(event) => onRoleChange(event.target.value as UserRole)}
              className="h-8 w-40 text-xs"
            >
              {(Object.keys(USER_ROLE_LABELS) as UserRole[]).map((roleKey) => (
                <option key={roleKey} value={roleKey}>
                  {USER_ROLE_LABELS[roleKey]}
                </option>
              ))}
            </Select>
          </div>
        ) : null}

        <div className="flex items-center gap-2.5 border-l border-border pl-3">
          <div className="hidden text-right sm:block">
            <p className="text-xs font-semibold leading-tight">{userName}</p>
            <p className="text-[11px] text-muted-foreground">
              {USER_ROLE_LABELS[role]}
            </p>
          </div>
          <div
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground"
            aria-hidden="true"
          >
            {getInitials(userName)}
          </div>
          <button
            type="button"
            onClick={handleLogout}
            aria-label="Sign out"
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">Logout</span>
          </button>
        </div>
      </div>
    </header>
  );
}
