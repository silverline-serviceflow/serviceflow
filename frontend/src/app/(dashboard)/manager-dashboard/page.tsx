"use client";

import { useEffect, useState } from "react";

import { ManagerDashboardView } from "@/features/dashboards/manager-dashboard-view";
import {
  getStoredAccessToken,
  getStoredAuthUser,
} from "@/services/auth-service";
import {
  dashboardService,
  type ManagerDashboardResponse,
} from "@/services/dashboard-service";

export default function ManagerDashboardPage() {
  const [data, setData] = useState<ManagerDashboardResponse | undefined>();
  const [isLoading, setIsLoading] = useState(false);
  const [userName, setUserName] = useState<string | undefined>();

  useEffect(() => {
    const token = getStoredAccessToken();
    const user = getStoredAuthUser();
    if (!token) {
      return;
    }

    let cancelled = false;
    void (async () => {
      setIsLoading(true);
      try {
        const res = await dashboardService.getManagerDashboard(token);
        if (!cancelled) {
          setUserName(user?.full_name);
          setData(res);
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <ManagerDashboardView
      data={data}
      isLoading={isLoading}
      userName={userName}
    />
  );
}
