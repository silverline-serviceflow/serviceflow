"use client";

import { useEffect, useState } from "react";

import { FrontDeskDashboardView } from "@/features/dashboards/front-desk-dashboard-view";
import {
  getStoredAccessToken,
  getStoredAuthUser,
} from "@/services/auth-service";
import {
  dashboardService,
  type FrontDeskDashboardResponse,
} from "@/services/dashboard-service";

export default function FrontDeskDashboardPage() {
  const [data, setData] = useState<FrontDeskDashboardResponse | undefined>();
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
        const res = await dashboardService.getFrontDeskDashboard(token);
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
    <FrontDeskDashboardView
      data={data}
      isLoading={isLoading}
      userName={userName}
    />
  );
}
