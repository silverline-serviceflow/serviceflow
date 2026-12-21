import Link from "next/link";
import { LockKeyhole } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { APP_NAME } from "@/lib/config";

export default function LoginPage() {
  return (
    <main className="flex min-h-screen items-center justify-center p-6">
      <Card className="w-full max-w-md">
        <CardHeader className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <div className="flex h-9 w-9 items-center justify-center rounded-md bg-primary text-primary-foreground">
              <LockKeyhole className="h-4 w-4" aria-hidden="true" />
            </div>
            <Badge variant="warning">Module under development</Badge>
          </div>
          <CardTitle>{APP_NAME} Sign In</CardTitle>
          <CardDescription>
            Internal employee login placeholder. Authentication and role-based
            access control (Owner / Manager, Technician, Front Desk) will be
            implemented in a dedicated Jira story.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <p className="rounded-md border border-border bg-muted/40 p-3 text-xs text-muted-foreground">
            There is no customer login or self-registration for this system.
          </p>
        </CardContent>
        <CardFooter className="flex justify-between gap-2">
          <Link href="/" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Back Home
          </Link>
          <Link href="/dashboard" className={buttonVariants({ size: "sm" })}>
            Dashboard Shell
          </Link>
        </CardFooter>
      </Card>
    </main>
  );
}
