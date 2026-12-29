"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Loader2, RefreshCw } from "lucide-react";

import {
  getNavItemsForRole,
  USER_ROLE_LABELS,
  type UserRole,
} from "@/constants/navigation";
import { FrontDeskDashboardView } from "@/features/dashboards/front-desk-dashboard-view";
import { ManagerDashboardView } from "@/features/dashboards/manager-dashboard-view";
import { TechnicianDashboardView } from "@/features/dashboards/technician-dashboard-view";
import { ApiClientError } from "@/services/api-client";
import {
  getStoredAccessToken,
  getStoredAuthUser,
} from "@/services/auth-service";
import {
  dashboardService,
  type FrontDeskDashboardResponse,
  type ManagerDashboardResponse,
  type TechnicianDashboardResponse,
} from "@/services/dashboard-service";

const ALL_ROLES: readonly UserRole[] = ["MANAGER", "TECHNICIAN", "FRONT_DESK"];

type LoadState = "idle" | "loading" | "ready" | "error";

interface DashboardSummaryState {
  manager?: ManagerDashboardResponse;
  technician?: TechnicianDashboardResponse;
  frontDesk?: FrontDeskDashboardResponse;
}

function resolvePrimaryRole(roles?: string[]): UserRole {
  if (roles?.includes("MANAGER")) return "MANAGER";
  if (roles?.includes("TECHNICIAN")) return "TECHNICIAN";
  if (roles?.includes("FRONT_DESK")) return "FRONT_DESK";
  return "MANAGER";
}

/**
 * Renders the approved v6 dashboard view for the active canonical staff role
 * (MANAGER, TECHNICIAN, FRONT_DESK) powered by M3 dashboard API data.
 */
export function RoleDashboardSwitcher() {
  const [activeRole, setActiveRole] = useState<UserRole>("MANAGER");
  const [userName, setUserName] = useState<string | undefined>(undefined);
  const [loadState, setLoadState] = useState<LoadState>("idle");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [apiData, setApiData] = useState<DashboardSummaryState>({});

  const fetchRoleMetrics = useCallback(async (role: UserRole) => {
    const token = getStoredAccessToken();
    if (!token) {
      setLoadState("idle");
      setErrorMessage(null);
      return;
    }

    setLoadState("loading");
    setErrorMessage(null);
    try {
      if (role === "MANAGER") {
        const res = await dashboardService.getManagerDashboard(token);
        setApiData((prev) => ({ ...prev, manager: res }));
      } else if (role === "TECHNICIAN") {
        const res = await dashboardService.getTechnicianDashboard(token);
        setApiData((prev) => ({ ...prev, technician: res }));
      } else {
        const res = await dashboardService.getFrontDeskDashboard(token);
        setApiData((prev) => ({ ...prev, frontDesk: res }));
      }
      setLoadState("ready");
    } catch (error) {
      const message =
        error instanceof ApiClientError
          ? error.message
          : "Unable to load dashboard metrics from the API.";
      setErrorMessage(message);
      setLoadState("error");
    }
  }, []);

  useEffect(() => {
    const storedUser = getStoredAuthUser();
    const storedRole = resolvePrimaryRole(storedUser?.roles);
    const token = getStoredAccessToken();
    if (!token) {
      return;
    }

    let cancelled = false;
    void (async () => {
      try {
        if (storedRole === "MANAGER") {
          const res = await dashboardService.getManagerDashboard(token);
          if (!cancelled) {
            setUserName(storedUser?.full_name);
            setActiveRole(storedRole);
            setApiData((prev) => ({ ...prev, manager: res }));
            setLoadState("ready");
          }
        } else if (storedRole === "TECHNICIAN") {
          const res = await dashboardService.getTechnicianDashboard(token);
          if (!cancelled) {
            setUserName(storedUser?.full_name);
            setActiveRole(storedRole);
            setApiData((prev) => ({ ...prev, technician: res }));
            setLoadState("ready");
          }
        } else {
          const res = await dashboardService.getFrontDeskDashboard(token);
          if (!cancelled) {
            setUserName(storedUser?.full_name);
            setActiveRole(storedRole);
            setApiData((prev) => ({ ...prev, frontDesk: res }));
            setLoadState("ready");
          }
        }
      } catch (error) {
        if (!cancelled) {
          setUserName(storedUser?.full_name);
          setActiveRole(storedRole);
          const message =
            error instanceof ApiClientError
              ? error.message
              : "Unable to load dashboard metrics from the API.";
          setErrorMessage(message);
          setLoadState("error");
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  function handleRoleSelect(role: UserRole) {
    setActiveRole(role);
    void fetchRoleMetrics(role);
  }

  const allowedNavCount = getNavItemsForRole(activeRole).length;
  const activeDataSource =
    activeRole === "MANAGER"
      ? apiData.manager?.data_source
      : activeRole === "TECHNICIAN"
        ? apiData.technician?.data_source
        : apiData.frontDesk?.data_source;
  const isLoading = loadState === "loading";

  return (
    <div className="min-h-screen bg-[#F5F9FC]">
      {/* Role-aware switcher & API state bar */}
      <div className="sticky top-0 z-30 border-b border-[#CBD5E1] bg-white/95 px-4 py-2 backdrop-blur-sm">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2">
          <div
            className="flex flex-wrap items-center gap-1.5"
            role="tablist"
            aria-label="Staff dashboard role views"
          >
            {ALL_ROLES.map((role) => {
              const isSelected = activeRole === role;
              return (
                <button
                  key={role}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  onClick={() => handleRoleSelect(role)}
                  className={`cursor-pointer rounded-full px-3 py-1 text-xs font-semibold transition-colors ${
                    isSelected
                      ? "bg-[#0369A1] text-white"
                      : "border border-[#CBD5E1] bg-white text-[#475569] hover:bg-[#EDF4FA] hover:text-[#0F172A]"
                  }`}
                >
                  {USER_ROLE_LABELS[role]}
                </button>
              );
            })}
            <span className="ml-1 hidden text-xs text-[#475569] sm:inline">
              {allowedNavCount} permitted routes
            </span>
          </div>

          <div className="flex items-center gap-2 text-xs">
            {loadState === "loading" ? (
              <span className="inline-flex items-center gap-1.5 text-[#0369A1]">
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                Loading API metrics...
              </span>
            ) : loadState === "ready" ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#DCFCE7] px-2.5 py-0.5 font-medium text-[#14532D]">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                API connected ({activeDataSource ?? "live"})
              </span>
            ) : loadState === "error" ? (
              <span
                role="alert"
                className="inline-flex items-center gap-1 rounded-full bg-[#FEE2E2] px-2.5 py-0.5 font-medium text-[#7F1D1D]"
              >
                <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
                {errorMessage}
              </span>
            ) : (
              <span className="rounded-full bg-[#E0F2FE] px-2.5 py-0.5 font-medium text-[#075985]">
                Sign in to load API metrics
              </span>
            )}

            <button
              type="button"
              onClick={() => void fetchRoleMetrics(activeRole)}
              aria-label="Refresh dashboard metrics"
              className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#CBD5E1] bg-white px-2 py-1 font-medium text-[#0F172A] hover:bg-[#EDF4FA]"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Refresh</span>
            </button>
          </div>
        </div>
      </div>

      {/* Approved v6 role-specific dashboard views powered by API data */}
      {activeRole === "MANAGER" ? (
        <ManagerDashboardView
          data={apiData.manager}
          isLoading={isLoading}
          userName={userName}
        />
      ) : activeRole === "TECHNICIAN" ? (
        <TechnicianDashboardView
          data={apiData.technician}
          isLoading={isLoading}
          userName={userName}
        />
      ) : (
        <FrontDeskDashboardView
          data={apiData.frontDesk}
          isLoading={isLoading}
          userName={userName}
        />
      )}
    </div>
  );
}
