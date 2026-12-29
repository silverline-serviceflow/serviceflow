"use client";

import type { FrontDeskDashboardResponse } from "@/services/dashboard-service";

export interface FrontDeskDashboardViewProps {
  data?: FrontDeskDashboardResponse;
  isLoading?: boolean;
  userName?: string;
}

function getInitials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("") || "FD";
}

function formatTimestamp(iso?: string): string {
  if (!iso) return "Awaiting live API sync";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatLabel(value: string): string {
  return value
    .toLowerCase()
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function FrontDeskDashboardView({
  data,
  isLoading = false,
  userName = "Front Desk",
}: FrontDeskDashboardViewProps) {
  const firstName = userName.split(/\s+/)[0] || "Front Desk";
  const intake = data?.intake_summary;
  const requests = data?.recent_service_requests.items ?? [];

  const metricValue = (value: number | undefined): string => {
    if (isLoading && value === undefined) return "…";
    if (value === undefined) return "—";
    return String(value);
  };

  return (
    <div className="min-h-screen bg-light-surface text-light-on-surface font-body antialiased">
      <div className="min-h-[1024px] flex bg-light-surface">
        <aside className="w-60 shrink-0 min-h-[1024px] bg-light-surface-container-lowest border-r border-light-outline-variant flex flex-col justify-between p-gutter-md">
          <div className="flex flex-col gap-gutter-lg">
            <div className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-xs">
              <div className="w-9 h-9 rounded bg-light-primary text-light-on-primary flex items-center justify-center shrink-0">
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  build_circle
                </span>
              </div>
              <div className="flex flex-col">
                <span className="font-headline text-title-lg text-light-primary leading-tight">
                  Silverline
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  ServiceFlow
                </span>
              </div>
            </div>
            <nav aria-label="Main navigation" className="flex flex-col gap-gutter-xs">
              <a
                href="/dashboard"
                aria-current="page"
                className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm rounded bg-light-secondary-container text-light-on-secondary-container transition-colors duration-state-change"
              >
                <span
                  className="material-symbols-outlined text-title-lg"
                  style={{ fontVariationSettings: "'FILL' 1" }}
                  aria-hidden="true"
                >
                  dashboard
                </span>
                <span className="font-label text-label-lg">Dashboard</span>
              </a>
              <a
                href="/customers"
                className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change"
              >
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  group
                </span>
                <span className="font-label text-label-lg">Customers</span>
              </a>
              <div className="flex flex-col gap-gutter-xs pt-gutter-sm">
                <div className="flex items-center justify-between px-gutter-sm py-gutter-xs text-light-on-surface-variant">
                  <div className="flex items-center gap-gutter-sm">
                    <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                      home_repair_service
                    </span>
                    <span className="font-label text-label-md">Repair Center</span>
                  </div>
                  <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                    expand_more
                  </span>
                </div>
                <div className="flex flex-col gap-gutter-xs pl-gutter-lg">
                  <a
                    href="/service-requests"
                    className="px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change"
                  >
                    <span>Service requests</span>
                  </a>
                  <a
                    href="/service-jobs"
                    className="px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change"
                  >
                    <span>Job cards</span>
                  </a>
                  <a
                    href="/technicians"
                    className="px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change"
                  >
                    <span>Technicians</span>
                  </a>
                  <a
                    href="/appointments"
                    className="px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change"
                  >
                    <span>Appointments</span>
                  </a>
                </div>
              </div>
              <a
                href="/payments"
                className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change"
              >
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  payments
                </span>
                <span className="font-label text-label-lg">Payments</span>
              </a>
            </nav>
          </div>
          <div className="pt-gutter-md border-t border-light-outline-variant">
            <div className="flex items-center gap-gutter-sm px-gutter-xs py-gutter-xs rounded">
              <div className="w-9 h-9 rounded-full bg-light-secondary-container text-light-on-secondary-container flex items-center justify-center shrink-0">
                <span className="font-label text-label-md">{getInitials(userName)}</span>
              </div>
              <div className="flex flex-col min-w-0">
                <span className="font-label text-label-md text-light-on-surface truncate">
                  {userName}
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Front Desk
                </span>
              </div>
            </div>
          </div>
        </aside>

        <main className="flex-1 min-w-0 p-gutter-xl">
          <div className="max-w-6xl mx-auto flex flex-col gap-gutter-lg">
            <header className="flex flex-wrap items-center justify-between gap-gutter-md">
              <div className="flex flex-col gap-gutter-xs">
                <p className="font-body text-body-sm text-light-on-surface-variant">
                  {data ? `Front Desk · Updated ${formatTimestamp(data.generated_at)}` : "Front Desk · Sign in to load live data"}
                </p>
                <h1 className="font-headline text-headline-lg text-light-on-surface text-balance">
                  {`Welcome, ${firstName}`}
                </h1>
              </div>
              <a
                href="/service-requests"
                className="inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm min-h-10 rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container transition-colors duration-state-change"
              >
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  add
                </span>
                <span className="font-label text-label-lg">Service requests</span>
              </a>
            </header>

            <section
              aria-label="Quick job lookup"
              className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-sm"
            >
              <h2 className="font-title text-title-lg text-light-on-surface">
                {"Quick job & customer lookup"}
              </h2>
              <div className="flex flex-wrap items-center gap-gutter-sm">
                <div className="relative flex-1 min-w-64">
                  <span
                    className="material-symbols-outlined text-light-on-surface-variant text-title-lg absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                    aria-hidden="true"
                  >
                    search
                  </span>
                  <input
                    type="search"
                    aria-label="Quick job lookup"
                    placeholder="Enter job no, customer phone, or IMEI..."
                    className="w-full pl-10 pr-gutter-md py-gutter-sm min-h-10 rounded bg-light-surface-container-lowest border border-light-outline-variant text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:ring-1 focus:ring-light-primary"
                  />
                </div>
                <a
                  href="/customers"
                  className="inline-flex items-center justify-center px-gutter-lg py-gutter-sm min-h-10 rounded bg-light-secondary-container text-light-on-secondary-container font-label text-label-lg"
                >
                  Find record
                </a>
              </div>
            </section>

            <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-md items-stretch">
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <span className="font-label text-label-md text-light-on-surface-variant">
                  New requests
                </span>
                <span className="font-headline text-display-lg text-light-primary tabular-nums">
                  {metricValue(intake?.new_requests_count)}
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Awaiting intake review
                </span>
              </article>

              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <span className="font-label text-label-md text-light-on-surface-variant">
                  Under review
                </span>
                <span className="font-headline text-display-lg text-light-tertiary tabular-nums">
                  {metricValue(intake?.under_review_requests_count)}
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Being screened by desk
                </span>
              </article>

              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <span className="font-label text-label-md text-light-on-surface-variant">
                  Active jobs
                </span>
                <span className="font-headline text-display-lg text-light-on-surface tabular-nums">
                  {metricValue(intake?.active_jobs_count)}
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Open repair & field jobs
                </span>
              </article>

              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <span className="font-label text-label-md text-light-on-surface-variant">
                  Pending payments
                </span>
                <span className="font-headline text-display-lg text-light-warning tabular-nums">
                  {metricValue(intake?.pending_payments_count)}
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Jobs with balance due
                </span>
              </article>
            </section>

            <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md overflow-hidden">
              <header className="px-gutter-lg py-gutter-md border-b border-light-outline-variant flex items-center justify-between">
                <h2 className="font-title text-title-lg text-light-on-surface">
                  Recent service requests
                </h2>
                <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                  {data ? `${data.recent_service_requests.total} total` : "Awaiting API data"}
                </span>
              </header>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant">
                        Request No
                      </th>
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant">
                        Customer
                      </th>
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant">
                        Category
                      </th>
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant">
                        Channel
                      </th>
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant">
                        Status
                      </th>
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant text-right">
                        Requested
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-light-surface-container-high">
                    {requests.length > 0 ? (
                      requests.map((req) => (
                        <tr key={req.request_number}>
                          <td className="px-gutter-lg py-gutter-md font-mono text-mono-md text-light-primary">
                            {req.request_number}
                          </td>
                          <td className="px-gutter-lg py-gutter-md font-title text-title-md text-light-on-surface">
                            {req.customer_name}
                          </td>
                          <td className="px-gutter-lg py-gutter-md font-body text-body-md text-light-on-surface">
                            {formatLabel(req.service_category)}
                          </td>
                          <td className="px-gutter-lg py-gutter-md font-body text-body-md text-light-on-surface-variant">
                            {formatLabel(req.request_channel)}
                          </td>
                          <td className="px-gutter-lg py-gutter-md">
                            <span className="inline-flex items-center px-gutter-sm py-gutter-xs rounded-full bg-light-secondary-container text-light-on-secondary-container font-label text-label-sm">
                              {formatLabel(req.request_status)}
                            </span>
                          </td>
                          <td className="px-gutter-lg py-gutter-md font-body text-body-sm text-light-on-surface-variant text-right tabular-nums">
                            {formatTimestamp(req.requested_at)}
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td
                          colSpan={6}
                          className="px-gutter-lg py-gutter-lg text-center font-body text-body-sm text-light-on-surface-variant"
                        >
                          {isLoading
                            ? "Loading recent service requests..."
                            : data
                              ? "No recent service requests found."
                              : "Sign in to load live service requests."}
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </main>
      </div>
    </div>
  );
}
