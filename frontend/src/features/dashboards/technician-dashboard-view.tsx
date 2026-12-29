"use client";

import type { TechnicianDashboardResponse } from "@/services/dashboard-service";

export interface TechnicianDashboardViewProps {
  data?: TechnicianDashboardResponse;
  isLoading?: boolean;
  userName?: string;
}

function getInitials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("") || "TC";
}

function formatLabel(value: string): string {
  return value
    .toLowerCase()
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function formatTimeRange(startIso: string, endIso: string): string {
  const start = new Date(startIso);
  const end = new Date(endIso);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
    return `${startIso} – ${endIso}`;
  }
  const opts: Intl.DateTimeFormatOptions = { hour: "2-digit", minute: "2-digit" };
  return `${start.toLocaleTimeString("en-GB", opts)} – ${end.toLocaleTimeString("en-GB", opts)}`;
}

export function TechnicianDashboardView({
  data,
  isLoading = false,
  userName = "Technician",
}: TechnicianDashboardViewProps) {
  const firstName = userName.split(/\s+/)[0] || "Technician";
  const jobs = data?.assigned_jobs.items ?? [];
  const appointments = data?.upcoming_appointments ?? [];
  const custody = data?.outstanding_parts_custody ?? [];

  const metricValue = (value: number | undefined): string => {
    if (isLoading && value === undefined) return "…";
    if (value === undefined) return "—";
    return String(value);
  };

  return (
    <div className="min-h-screen bg-light-surface text-light-on-surface font-body antialiased">
      <div className="min-h-[1024px] flex flex-col lg:flex-row bg-light-surface pb-24 lg:pb-0">
        <aside className="hidden lg:flex w-60 shrink-0 min-h-[1024px] bg-light-surface-container-lowest border-r border-light-outline-variant p-gutter-md flex-col justify-between">
          <div className="flex flex-col gap-gutter-lg">
            <div className="flex items-center gap-gutter-sm px-gutter-xs py-gutter-xs">
              <div className="w-9 h-9 rounded bg-light-primary text-light-on-primary flex items-center justify-center shrink-0">
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  build_circle
                </span>
              </div>
              <div className="flex flex-col">
                <span className="font-headline text-title-md text-light-on-surface leading-tight">
                  Silverline
                </span>
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  ServiceFlow
                </span>
              </div>
            </div>
            <nav aria-label="Technician sidebar" className="flex flex-col gap-gutter-xs">
              <a
                href="/technician-my-day-mobile"
                aria-current="page"
                className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm min-h-10 rounded bg-light-secondary-container text-light-on-secondary-container"
              >
                <span
                  className="material-symbols-outlined text-title-lg"
                  style={{ fontVariationSettings: "'FILL' 1" }}
                  aria-hidden="true"
                >
                  today
                </span>
                <span className="font-label text-label-lg">My Day</span>
              </a>
              <a
                href="/service-jobs"
                className="flex items-center justify-between px-gutter-sm py-gutter-sm min-h-10 rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface"
              >
                <span className="flex items-center gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                    assignment
                  </span>
                  <span className="font-label text-label-lg">My Jobs</span>
                </span>
                {data ? (
                  <span className="px-gutter-xs py-0.5 rounded-full bg-light-surface-container text-light-on-surface-variant font-label text-label-sm tabular-nums">
                    {data.assigned_jobs_count}
                  </span>
                ) : null}
              </a>
              <a
                href="/inventory"
                className="flex items-center justify-between px-gutter-sm py-gutter-sm min-h-10 rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface"
              >
                <span className="flex items-center gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                    inventory_2
                  </span>
                  <span className="font-label text-label-lg">My Parts</span>
                </span>
                {data ? (
                  <span className="px-gutter-xs py-0.5 rounded-full bg-light-warning-container text-light-on-warning-container font-label text-label-sm tabular-nums">
                    {data.outstanding_custody_items_count}
                  </span>
                ) : null}
              </a>
              <a
                href="/appointments"
                className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm min-h-10 rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface"
              >
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  event
                </span>
                <span className="font-label text-label-lg">Appointments</span>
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
                  Technician
                </span>
              </div>
            </div>
          </div>
        </aside>

        <header className="lg:hidden sticky top-0 z-20 bg-light-surface-container-lowest border-b border-light-outline-variant px-gutter-md py-gutter-md flex items-center justify-between gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm">
            <div className="w-10 h-10 rounded-full bg-light-primary text-light-on-primary flex items-center justify-center shrink-0">
              <span className="font-label text-label-md">{getInitials(userName)}</span>
            </div>
            <div className="flex flex-col">
              <h1 className="font-headline text-title-lg text-light-on-surface leading-tight">
                {`Hi, ${firstName}`}
              </h1>
              <p className="font-body text-body-sm text-light-on-surface-variant">
                {data ? "Live technician queue" : "Sign in to load queue"}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-gutter-xs">
            <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-success-container text-light-on-success-container">
              <span className="w-2 h-2 rounded-full bg-light-success" aria-hidden="true" />
              <span className="font-label text-label-sm">On duty</span>
            </span>
          </div>
        </header>

        <main className="flex-1 min-w-0 px-gutter-md py-gutter-lg lg:p-gutter-xl">
          <div className="max-w-6xl mx-auto flex flex-col gap-gutter-lg">
            <header className="hidden lg:flex items-center justify-between gap-gutter-md">
              <div className="flex flex-col gap-gutter-xs">
                <p className="font-body text-body-sm text-light-on-surface-variant">
                  {data ? "Synced with /dashboards/technician" : "Sign in to load technician dashboard"}
                </p>
                <h1 className="font-headline text-headline-lg text-light-on-surface">
                  {`Welcome, ${firstName}`}
                </h1>
              </div>
              <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-success-container text-light-on-success-container">
                <span className="w-2 h-2 rounded-full bg-light-success" aria-hidden="true" />
                <span className="font-label text-label-sm">On duty</span>
              </span>
            </header>

            <section
              aria-label="Today at a glance"
              className="grid grid-cols-1 sm:grid-cols-3 gap-gutter-sm lg:gap-gutter-md items-stretch"
            >
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md flex flex-col justify-between gap-gutter-xs">
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  Assigned jobs
                </span>
                <span className="font-headline text-headline-md text-light-on-surface tabular-nums">
                  {metricValue(data?.assigned_jobs_count)}
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Active in your queue
                </span>
              </article>
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md flex flex-col justify-between gap-gutter-xs">
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  Upcoming visits
                </span>
                <span className="font-headline text-headline-md text-light-info tabular-nums">
                  {metricValue(data?.upcoming_appointments_count)}
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Scheduled appointments
                </span>
              </article>
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md flex flex-col justify-between gap-gutter-xs">
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  Parts with me
                </span>
                <span className="font-headline text-headline-md text-light-primary tabular-nums">
                  {metricValue(data?.outstanding_custody_items_count)}
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Outstanding custody items
                </span>
              </article>
            </section>

            <section aria-label="My assigned jobs" className="flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between">
                <h2 className="font-title text-title-lg text-light-on-surface">
                  My assigned jobs
                </h2>
                <a href="/service-jobs" className="font-label text-label-md text-light-primary">
                  See all
                </a>
              </div>
              {jobs.length > 0 ? (
                <div className="flex flex-col gap-gutter-sm">
                  {jobs.map((job) => (
                    <article
                      key={job.job_number}
                      className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md flex flex-col gap-gutter-md"
                    >
                      <header className="flex items-start justify-between gap-gutter-sm">
                        <div className="flex flex-col gap-gutter-xs">
                          <span className="font-mono text-mono-md text-light-primary">
                            {job.job_number}
                          </span>
                          <h3 className="font-title text-title-md text-light-on-surface">
                            {formatLabel(job.job_type)}
                          </h3>
                        </div>
                        <span
                          role="status"
                          className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-info-container text-light-on-info-container shrink-0"
                        >
                          <span className="font-label text-label-sm">
                            {formatLabel(job.current_status)}
                          </span>
                        </span>
                      </header>
                      <p className="font-body text-body-sm text-light-on-surface-variant">
                        {`${formatLabel(job.service_mode)} · Priority: ${formatLabel(job.priority)}`}
                      </p>
                      <footer className="grid grid-cols-2 gap-gutter-sm">
                        <a
                          href="/service-jobs"
                          className="inline-flex items-center justify-center gap-gutter-xs px-gutter-sm py-gutter-sm min-h-[40px] rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container transition-colors duration-state-change"
                        >
                          <span className="font-label text-label-md">Open job</span>
                        </a>
                        <a
                          href="/inventory"
                          className="inline-flex items-center justify-center gap-gutter-xs px-gutter-sm py-gutter-sm min-h-[40px] rounded bg-light-surface-container-lowest text-light-on-surface border border-light-outline-variant hover:bg-light-surface-container-low transition-colors duration-state-change"
                        >
                          <span className="font-label text-label-md">Parts</span>
                        </a>
                      </footer>
                    </article>
                  ))}
                </div>
              ) : (
                <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md font-body text-body-sm text-light-on-surface-variant">
                  {isLoading
                    ? "Loading assigned jobs..."
                    : data
                      ? "No jobs currently assigned to you."
                      : "Sign in to load your assigned jobs."}
                </div>
              )}
            </section>

            <section aria-label="Upcoming field visits" className="flex flex-col gap-gutter-sm">
              <h2 className="font-title text-title-lg text-light-on-surface">
                Upcoming field visits
              </h2>
              {appointments.length > 0 ? (
                <div className="flex flex-col gap-gutter-sm">
                  {appointments.map((appt) => (
                    <article
                      key={`${appt.job_number}-${appt.scheduled_start}`}
                      className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md flex flex-col gap-gutter-sm"
                    >
                      <header className="flex items-start justify-between gap-gutter-sm">
                        <div className="flex flex-col gap-gutter-xs">
                          <span className="font-mono text-mono-md text-light-primary tabular-nums">
                            {`${formatTimeRange(appt.scheduled_start, appt.scheduled_end)} · ${appt.job_number}`}
                          </span>
                          <span className="font-body text-body-sm text-light-on-surface-variant">
                            {`Customer confirmation: ${formatLabel(appt.customer_confirmation_status)}`}
                          </span>
                        </div>
                        <span className="inline-flex items-center px-gutter-sm py-gutter-xs rounded-full bg-light-secondary-container text-light-on-secondary-container shrink-0 font-label text-label-sm">
                          {formatLabel(appt.visit_status)}
                        </span>
                      </header>
                    </article>
                  ))}
                </div>
              ) : (
                <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md font-body text-body-sm text-light-on-surface-variant">
                  {isLoading
                    ? "Loading upcoming visits..."
                    : data
                      ? "No upcoming field visits scheduled."
                      : "Sign in to load upcoming visits."}
                </div>
              )}
            </section>

            <section aria-label="Parts in custody" className="flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between">
                <h2 className="font-title text-title-lg text-light-on-surface">
                  Parts with me
                </h2>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Log usage before closing
                </span>
              </div>
              <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md divide-y divide-light-surface-container-high">
                {custody.length > 0 ? (
                  custody.map((item) => (
                    <div
                      key={`${item.sku}-${item.job_number}`}
                      className="p-gutter-md flex items-center justify-between gap-gutter-sm"
                    >
                      <div className="flex flex-col gap-gutter-xs min-w-0">
                        <span className="font-title text-title-md text-light-on-surface">
                          {item.part_name}
                        </span>
                        <span className="font-mono text-mono-md text-light-on-surface-variant tabular-nums">
                          {`${item.job_number} · ${item.sku} · ${item.outstanding_quantity} outstanding`}
                        </span>
                      </div>
                      <div className="flex items-center gap-gutter-xs shrink-0">
                        <a
                          href="/inventory"
                          className="inline-flex items-center px-gutter-sm py-gutter-xs min-h-[36px] rounded bg-light-secondary-container text-light-on-secondary-container font-label text-label-md"
                        >
                          Manage
                        </a>
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="p-gutter-md font-body text-body-sm text-light-on-surface-variant">
                    {isLoading
                      ? "Loading custody items..."
                      : data
                        ? "No outstanding parts in custody."
                        : "Sign in to load parts in custody."}
                  </div>
                )}
              </div>
            </section>
          </div>
        </main>

        <nav
          aria-label="Technician navigation"
          className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-light-surface-container-lowest border-t border-light-outline-variant px-gutter-sm py-gutter-xs grid grid-cols-4 gap-gutter-xs"
        >
          <a
            href="/technician-my-day-mobile"
            aria-current="page"
            className="flex flex-col items-center justify-center gap-gutter-xs py-gutter-xs rounded text-light-primary"
          >
            <span
              className="material-symbols-outlined text-title-lg"
              style={{ fontVariationSettings: "'FILL' 1" }}
              aria-hidden="true"
            >
              today
            </span>
            <span className="font-label text-label-sm">My Day</span>
          </a>
          <a
            href="/service-jobs"
            className="flex flex-col items-center justify-center gap-gutter-xs py-gutter-xs rounded text-light-on-surface-variant"
          >
            <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
              assignment
            </span>
            <span className="font-label text-label-sm">Jobs</span>
          </a>
          <a
            href="/inventory"
            className="flex flex-col items-center justify-center gap-gutter-xs py-gutter-xs rounded text-light-on-surface-variant"
          >
            <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
              inventory_2
            </span>
            <span className="font-label text-label-sm">My Parts</span>
          </a>
          <a
            href="/appointments"
            className="flex flex-col items-center justify-center gap-gutter-xs py-gutter-xs rounded text-light-on-surface-variant"
          >
            <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
              event
            </span>
            <span className="font-label text-label-sm">Visits</span>
          </a>
        </nav>
      </div>
    </div>
  );
}
