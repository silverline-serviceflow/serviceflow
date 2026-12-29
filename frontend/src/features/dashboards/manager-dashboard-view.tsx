"use client";

import type { ManagerDashboardResponse } from "@/services/dashboard-service";

export interface ManagerDashboardViewProps {
  data?: ManagerDashboardResponse;
  isLoading?: boolean;
  userName?: string;
}

function formatLkr(amount: string | undefined): string {
  if (!amount) return "—";
  const numeric = Number(amount);
  if (Number.isNaN(numeric)) return `LKR ${amount}`;
  return `LKR ${numeric.toLocaleString("en-LK", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function getInitials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("") || "OM";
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

export function ManagerDashboardView({
  data,
  isLoading = false,
  userName = "Owner / Manager",
}: ManagerDashboardViewProps) {
  const firstName = userName.split(/\s+/)[0] || "Manager";
  const pendingCount = data?.pending_approvals.pending_part_requests;
  const openJobs = data?.job_summary.open_jobs;
  const overdueJobs = data?.job_summary.overdue_jobs;
  const inProgressJobs = data?.job_summary.in_progress_jobs;
  const completedJobs = data?.job_summary.completed_jobs_in_range;
  const lowStockCount = data?.inventory_alerts.low_stock_parts_count;
  const custodyTechCount = data?.inventory_alerts.technicians_with_outstanding_custody;
  const workload = data?.technician_workload ?? [];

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
              <div className="flex flex-col gap-gutter-xs pt-gutter-sm">
                <div className="flex items-center justify-between px-gutter-sm py-gutter-xs text-light-on-surface-variant">
                  <div className="flex items-center gap-gutter-sm">
                    <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                      inventory_2
                    </span>
                    <span className="font-label text-label-md">{"Inventory & Parts"}</span>
                  </div>
                  <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                    expand_more
                  </span>
                </div>
                <div className="flex flex-col gap-gutter-xs pl-gutter-lg">
                  <a
                    href="/inventory"
                    className="flex items-center justify-between px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change"
                  >
                    <span>Parts requests</span>
                    {pendingCount !== undefined && pendingCount > 0 ? (
                      <span
                        role="status"
                        className="inline-flex items-center justify-center min-w-6 h-6 px-gutter-xs rounded-full bg-light-tertiary-container text-light-on-tertiary-container tabular-nums"
                      >
                        <span className="font-label text-label-sm">{pendingCount}</span>
                      </span>
                    ) : null}
                  </a>
                  <a
                    href="/inventory"
                    className="px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change"
                  >
                    <span>Stock</span>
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
              <a
                href="/reports"
                className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change"
              >
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  bar_chart
                </span>
                <span className="font-label text-label-lg">Reports</span>
              </a>
            </nav>
          </div>
          <div className="pt-gutter-md border-t border-light-outline-variant">
            <div className="flex items-center gap-gutter-sm px-gutter-xs py-gutter-xs rounded">
              <div className="w-9 h-9 rounded-full bg-light-primary-container text-light-on-primary-container flex items-center justify-center shrink-0">
                <span className="font-label text-label-md">{getInitials(userName)}</span>
              </div>
              <div className="flex flex-col min-w-0">
                <span className="font-label text-label-md text-light-on-surface truncate">
                  {userName}
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Owner / Manager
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
                  {data ? `Updated ${formatTimestamp(data.generated_at)}` : "Sign in to load dashboard metrics"}
                </p>
                <h1 className="font-headline text-headline-lg text-light-on-surface text-balance">
                  {`Welcome, ${firstName}`}
                </h1>
              </div>
              <div className="flex items-center gap-gutter-md">
                <div className="relative">
                  <span
                    className="material-symbols-outlined text-light-on-surface-variant text-title-lg absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                    aria-hidden="true"
                  >
                    search
                  </span>
                  <input
                    type="search"
                    aria-label="Search jobs, customers, or IMEI"
                    placeholder="Search job no, customer, or IMEI..."
                    className="w-72 pl-10 pr-gutter-md py-gutter-sm min-h-[40px] rounded bg-light-surface-container-lowest border border-light-outline-variant text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:ring-1 focus:ring-light-primary"
                  />
                </div>
                <a
                  href="/service-jobs"
                  className="inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm min-h-[40px] rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-light-primary transition-colors duration-state-change ease-state-change"
                >
                  <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                    add
                  </span>
                  <span className="font-label text-label-lg">View job cards</span>
                </a>
              </div>
            </header>

            <section
              aria-label="Operational summary"
              className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-md items-stretch"
            >
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <header className="flex items-center justify-between gap-gutter-sm">
                  <h2 className="font-label text-label-md text-light-on-surface-variant">
                    Open jobs
                  </h2>
                  <span className="material-symbols-outlined text-light-primary text-title-lg" aria-hidden="true">
                    assignment
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-xs">
                  <p className="font-headline text-display-lg text-light-on-surface tabular-nums">
                    {metricValue(openJobs)}
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                    {data
                      ? `${inProgressJobs ?? 0} in progress · ${completedJobs ?? 0} completed`
                      : "From /dashboards/manager"}
                  </p>
                </div>
              </article>

              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <header className="flex items-center justify-between gap-gutter-sm">
                  <h2 className="font-label text-label-md text-light-on-surface-variant">
                    Overdue jobs
                  </h2>
                  <span className="material-symbols-outlined text-light-warning text-title-lg" aria-hidden="true">
                    hourglass_top
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-xs">
                  <p className="font-headline text-display-lg text-light-on-surface tabular-nums">
                    {metricValue(overdueJobs)}
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                    {data ? "Past target completion date" : "From /dashboards/manager"}
                  </p>
                </div>
              </article>

              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <header className="flex items-center justify-between gap-gutter-sm">
                  <h2 className="font-label text-label-md text-light-on-surface-variant">
                    Pending approvals
                  </h2>
                  <span className="material-symbols-outlined text-light-tertiary text-title-lg" aria-hidden="true">
                    fact_check
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-xs">
                  <p className="font-headline text-display-lg text-light-on-surface tabular-nums">
                    {metricValue(pendingCount)}
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant">
                    Parts requests awaiting review
                  </p>
                </div>
              </article>

              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <header className="flex items-center justify-between gap-gutter-sm">
                  <h2 className="font-label text-label-md text-light-on-surface-variant">
                    Low stock alerts
                  </h2>
                  <span className="material-symbols-outlined text-light-info text-title-lg" aria-hidden="true">
                    inventory_2
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-xs">
                  <p className="font-headline text-display-lg text-light-on-surface tabular-nums">
                    {metricValue(lowStockCount)}
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                    {data
                      ? `${custodyTechCount ?? 0} techs with open custody`
                      : "From /dashboards/manager"}
                  </p>
                </div>
              </article>
            </section>

            <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
              <div className="lg:col-span-8 flex flex-col gap-gutter-md">
                <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                  <div className="flex flex-col">
                    <h2 className="font-headline text-headline-md text-light-on-surface">
                      Technician workload
                    </h2>
                    <p className="font-body text-body-sm text-light-on-surface-variant">
                      Active assigned jobs returned by the Manager dashboard API
                    </p>
                  </div>
                  <a href="/technicians" className="font-label text-label-md text-light-primary hover:underline">
                    View technicians
                  </a>
                </div>
                <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md overflow-hidden">
                  <table className="w-full text-left border-collapse">
                    <thead className="bg-light-surface-container-low border-b border-light-outline-variant">
                      <tr>
                        <th scope="col" className="px-gutter-md py-gutter-sm text-light-on-surface-variant">
                          <span className="font-label text-label-md">Technician</span>
                        </th>
                        <th scope="col" className="px-gutter-md py-gutter-sm text-light-on-surface-variant text-right">
                          <span className="font-label text-label-md">Active jobs</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-light-surface-container-high">
                      {workload.length > 0 ? (
                        workload.map((tech) => (
                          <tr
                            key={tech.technician_name}
                            className="hover:bg-light-surface-container-low transition-colors duration-state-change"
                          >
                            <td className="px-gutter-md py-gutter-md font-body text-body-md text-light-on-surface">
                              {tech.technician_name}
                            </td>
                            <td className="px-gutter-md py-gutter-md text-right font-mono text-mono-md text-light-primary tabular-nums">
                              {tech.active_job_count}
                            </td>
                          </tr>
                        ))
                      ) : (
                        <tr>
                          <td
                            colSpan={2}
                            className="px-gutter-md py-gutter-lg text-center font-body text-body-sm text-light-on-surface-variant"
                          >
                            {isLoading
                              ? "Loading technician workload..."
                              : data
                                ? "No active technician assignments in this range."
                                : "Sign in to load live technician workload."}
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="lg:col-span-4 flex flex-col gap-gutter-lg">
                <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
                  <header className="flex items-center justify-between gap-gutter-sm">
                    <h2 className="font-title text-title-lg text-light-on-surface">
                      Payment summary
                    </h2>
                    <a href="/payments" className="font-label text-label-md text-light-primary hover:underline">
                      Payments
                    </a>
                  </header>
                  <div className="flex flex-col gap-gutter-md">
                    <div className="flex flex-col gap-gutter-xs p-gutter-sm rounded bg-light-surface-container-low">
                      <span className="font-body text-body-sm text-light-on-surface-variant">
                        Total collected
                      </span>
                      <span className="font-mono text-mono-md text-light-primary tabular-nums">
                        {formatLkr(data?.payment_summary.total_collected_amount)}
                      </span>
                    </div>
                    <div className="flex flex-col gap-gutter-xs p-gutter-sm rounded bg-light-surface-container-low">
                      <span className="font-body text-body-sm text-light-on-surface-variant">
                        Outstanding balance
                      </span>
                      <span className="font-mono text-mono-md text-light-warning tabular-nums">
                        {formatLkr(data?.payment_summary.outstanding_balance_amount)}
                      </span>
                    </div>
                  </div>
                </article>

                <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
                  <header className="flex items-start justify-between gap-gutter-sm">
                    <div className="flex flex-col gap-gutter-xs">
                      <h2 className="font-title text-title-lg text-light-on-surface">
                        Parts approval needed
                      </h2>
                      <p className="font-mono text-mono-md text-light-on-surface-variant">
                        {data ? `${pendingCount ?? 0} pending request(s)` : "Sign in to load approvals"}
                      </p>
                    </div>
                    <span className="inline-flex items-center justify-center px-gutter-sm py-gutter-xs rounded-full bg-light-warning-container text-light-on-warning-container font-label text-label-sm">
                      {pendingCount && pendingCount > 0 ? "Pending" : "Clear"}
                    </span>
                  </header>
                  <footer className="flex items-center gap-gutter-sm">
                    <a
                      href="/inventory"
                      className="inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm min-h-[40px] rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-light-primary transition-colors duration-state-change ease-state-change"
                    >
                      <span className="font-label text-label-lg">Review requests</span>
                    </a>
                  </footer>
                </article>
              </div>
            </section>
          </div>
        </main>
      </div>
    </div>
  );
}
