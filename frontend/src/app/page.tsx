import Link from "next/link";
import { ArrowRight, ShieldCheck, Wrench } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { APP_DESCRIPTION, APP_NAME } from "@/lib/config";

export default function HomePage() {
  return (
    <main className="flex min-h-screen items-center justify-center p-6">
      <Card className="w-full max-w-xl">
        <CardHeader className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex h-10 w-10 items-center justify-center rounded-md bg-primary text-primary-foreground">
              <Wrench className="h-5 w-5" aria-hidden="true" />
            </div>
            <Badge variant="outline">Foundation v0.1.0</Badge>
          </div>
          <CardTitle className="text-2xl">{APP_NAME}</CardTitle>
          <CardDescription>{APP_DESCRIPTION}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="flex items-start gap-2.5 rounded-md border border-border bg-muted/40 p-3 text-sm text-muted-foreground">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>
              Staff-only internal portal for Owner / Manager, Technician, and
              Front Desk roles. No public customer registration or portal.
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <Link href="/dashboard" className={buttonVariants()}>
              Open Dashboard Shell
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <Link
              href="/login"
              className={buttonVariants({ variant: "outline" })}
            >
              Staff Login Placeholder
            </Link>
          </div>
        </CardContent>
      </Card>
    </main>
  );
}
