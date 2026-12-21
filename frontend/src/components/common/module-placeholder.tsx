import { Construction } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

interface ModulePlaceholderProps {
  title: string;
  description: string;
  jiraHint?: string;
}

export function ModulePlaceholder({
  title,
  description,
  jiraHint,
}: ModulePlaceholderProps) {
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{description}</p>
        </div>
        <Badge variant="warning">Module under development</Badge>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Construction
              className="h-4 w-4 text-muted-foreground"
              aria-hidden="true"
            />
            <CardTitle className="text-base">Module under development</CardTitle>
          </div>
          <CardDescription>
            This route is scaffolded as part of the Silverline ServiceFlow
            foundation. Business workflows, API integrations, and role-based
            permissions will be added in upcoming Jira stories.
          </CardDescription>
        </CardHeader>
        {jiraHint ? (
          <CardContent>
            <p className="text-xs text-muted-foreground">
              Planned next: {jiraHint}
            </p>
          </CardContent>
        ) : null}
      </Card>
    </section>
  );
}
