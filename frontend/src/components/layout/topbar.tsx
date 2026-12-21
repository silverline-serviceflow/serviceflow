import Link from "next/link";

import { APP_NAME } from "@/lib/config";
import { Badge } from "@/components/ui/badge";

export function Topbar() {
  return (
    <header className="flex h-16 items-center justify-between border-b border-border bg-card px-6">
      <div className="flex items-center gap-3">
        <Link href="/dashboard" className="text-sm font-semibold md:hidden">
          {APP_NAME}
        </Link>
        <Badge variant="outline">Internal Staff Only</Badge>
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
