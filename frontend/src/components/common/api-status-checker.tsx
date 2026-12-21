"use client";

import { useState } from "react";
import { Activity, RefreshCw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { API_BASE_URL } from "@/lib/config";
import { ApiClientError, healthService } from "@/services/api-client";

type CheckState = "idle" | "checking" | "ok" | "error";

interface EndpointCheck {
  state: CheckState;
  detail: string;
}

const INITIAL_CHECK: EndpointCheck = {
  state: "idle",
  detail: "Not checked yet.",
};

function badgeVariantFor(state: CheckState) {
  if (state === "ok") return "success";
  if (state === "error") return "error";
  if (state === "checking") return "warning";
  return "outline";
}

function badgeLabelFor(state: CheckState) {
  if (state === "ok") return "Healthy";
  if (state === "error") return "Unavailable";
  if (state === "checking") return "Checking...";
  return "Pending";
}

function formatError(error: unknown): string {
  if (error instanceof ApiClientError) {
    return `${error.message} (${error.code})`;
  }
  return error instanceof Error ? error.message : "Unknown connectivity error.";
}

export function ApiStatusChecker() {
  const [live, setLive] = useState<EndpointCheck>(INITIAL_CHECK);
  const [ready, setReady] = useState<EndpointCheck>(INITIAL_CHECK);
  const [apiInfo, setApiInfo] = useState<EndpointCheck>(INITIAL_CHECK);
  const [isRunning, setIsRunning] = useState(false);

  async function runChecks() {
    setIsRunning(true);
    setLive({ state: "checking", detail: "Calling /health/live..." });
    setReady({ state: "checking", detail: "Calling /health/ready..." });
    setApiInfo({ state: "checking", detail: "Calling /api/v1/..." });

    const [liveResult, readyResult, infoResult] = await Promise.allSettled([
      healthService.getLiveness(),
      healthService.getReadiness(),
      healthService.getApiInfo(),
    ]);

    if (liveResult.status === "fulfilled") {
      setLive({
        state: "ok",
        detail: `${liveResult.value.service} (${liveResult.value.status})`,
      });
    } else {
      setLive({ state: "error", detail: formatError(liveResult.reason) });
    }

    if (readyResult.status === "fulfilled") {
      setReady({
        state: readyResult.value.status === "ready" ? "ok" : "error",
        detail: `Database: ${readyResult.value.database}`,
      });
    } else {
      setReady({ state: "error", detail: formatError(readyResult.reason) });
    }

    if (infoResult.status === "fulfilled") {
      setApiInfo({
        state: "ok",
        detail: `${infoResult.value.name} v${infoResult.value.version} (${infoResult.value.api_version})`,
      });
    } else {
      setApiInfo({ state: "error", detail: formatError(infoResult.reason) });
    }

    setIsRunning(false);
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            <CardTitle className="text-base">Backend API Connectivity</CardTitle>
          </div>
          <CardDescription>
            Verify browser-to-FastAPI communication using{" "}
            <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">
              {API_BASE_URL}
            </code>
          </CardDescription>
        </div>
        <Button onClick={runChecks} disabled={isRunning} size="sm" variant="outline">
          <RefreshCw
            className={isRunning ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"}
            aria-hidden="true"
          />
          Check Health
        </Button>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="grid gap-3 md:grid-cols-3">
          <StatusTile label="GET /health/live" check={live} />
          <StatusTile label="GET /health/ready" check={ready} />
          <StatusTile label="GET /api/v1/" check={apiInfo} />
        </div>
      </CardContent>
    </Card>
  );
}

function StatusTile({ label, check }: { label: string; check: EndpointCheck }) {
  return (
    <div className="rounded-md border border-border bg-muted/40 p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-xs font-medium">{label}</span>
        <Badge variant={badgeVariantFor(check.state)}>
          {badgeLabelFor(check.state)}
        </Badge>
      </div>
      <p className="mt-2 break-words text-xs text-muted-foreground">
        {check.detail}
      </p>
    </div>
  );
}
