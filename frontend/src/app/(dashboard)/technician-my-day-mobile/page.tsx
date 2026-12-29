"use client";

import { useEffect, useState } from "react";

import { TechnicianDashboardView } from "@/features/dashboards/technician-dashboard-view";
import {
  getStoredAccessToken,
  getStoredAuthUser,
} from "@/services/auth-service";
import {
  dashboardService,
  type TechnicianDashboardResponse,
} from "@/services/dashboard-service";

export default function TechnicianMyDayMobilePage() {
  const [data, setData] = useState<TechnicianDashboardResponse | undefined>();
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
        const res = await dashboardService.getTechnicianDashboard(token);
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
    <TechnicianDashboardView
      data={data}
      isLoading={isLoading}
      userName={userName}
    />
  );
}
