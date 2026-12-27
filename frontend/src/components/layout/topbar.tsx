"use client";

import Link from "next/link";
import { Menu } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { APP_NAME } from "@/lib/config";

interface TopbarProps {
  onOpenMobileMenu?: () => void;
}

export function Topbar({ onOpenMobileMenu }: TopbarProps) {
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
      <div className="flex items-center gap-3 text-xs text-muted-foreground">
        <Link
          href="/login"
          className="rounded-md px-2.5 py-1.5 hover:bg-muted hover:text-foreground"
        >
          Login Placeholder
        </Link>
      </div>
    </header>
  );
}
