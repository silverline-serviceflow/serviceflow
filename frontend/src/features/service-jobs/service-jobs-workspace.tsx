"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  Loader2,
  RefreshCw,
  Search,
  Stethoscope,
  X,
} from "lucide-react";

import { DashboardShell } from "@/components/layout/dashboard-shell";
import { ApiClientError } from "@/services/api-client";
import {
  getStoredAccessToken,
  getStoredAuthUser,
} from "@/services/auth-service";
import { serviceFlowService } from "@/services/service-flow-service";
import {
  JOB_STATUSES,
  SERVICE_CATEGORIES,
  type DiagnosisRecord,
  type JobStatus,
  type JobStatusHistory,
  type ServiceCategory,
  type ServiceJob,
} from "@/types/service";

const PAGE_SIZE = 10;

function formatLabel(value: string): string {
  return value
    .toLowerCase()
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function formatDateTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatLkr(amount?: string | null): string {
  if (!amount) return "—";
  const n = Number(amount);
  if (Number.isNaN(n)) return `LKR ${amount}`;
  return `LKR ${n.toLocaleString("en-LK", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function getErrorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiClientError ? error.message : fallback;
}

function statusBadgeClass(status: JobStatus): string {
  switch (status) {
    case "COMPLETED":
    case "CLOSED":
      return "bg-[#DCFCE7] text-[#14532D]";
    case "IN_PROGRESS":
    case "ASSIGNED":
    case "APPROVED":
      return "bg-[#E0F2FE] text-[#075985]";
    case "ON_HOLD":
    case "AWAITING_CUSTOMER_APPROVAL":
      return "bg-[#FEF3C7] text-[#92400E]";
    case "CANCELLED":
      return "bg-[#FEE2E2] text-[#7F1D1D]";
    default:
      return "bg-[#F1F5F9] text-[#334155]";
  }
}

export function ServiceJobsWorkspace() {
  const [token, setToken] = useState<string | null>(null);
  const [canUpdateStatus, setCanUpdateStatus] = useState(false);
  const [authChecked, setAuthChecked] = useState(false);

  const [banner, setBanner] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  // List & filters
  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<JobStatus | "">("");
  const [typeFilter, setTypeFilter] = useState<ServiceCategory | "">("");
  const [page, setPage] = useState(1);
  const [jobs, setJobs] = useState<ServiceJob[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Selected job detail
  const [selectedJob, setSelectedJob] = useState<ServiceJob | null>(null);
  const [history, setHistory] = useState<JobStatusHistory[]>([]);
  const [diagnoses, setDiagnoses] = useState<DiagnosisRecord[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);

  // Status update form
  const [nextStatus, setNextStatus] = useState<JobStatus>("IN_PROGRESS");
  const [statusNote, setStatusNote] = useState("");
  const [updatingStatus, setUpdatingStatus] = useState(false);

  const loadJobs = useCallback(
    async (
      accessToken: string,
      opts: {
        search?: string;
        status?: JobStatus | "";
        type?: ServiceCategory | "";
        page?: number;
      } = {},
    ) => {
      setLoading(true);
      setError(null);
      try {
        const res = await serviceFlowService.listJobs(accessToken, {
          search: opts.search || undefined,
          current_status: opts.status || undefined,
          job_type: opts.type || undefined,
          page: opts.page ?? 1,
          page_size: PAGE_SIZE,
        });
        setJobs(res.items);
        setTotal(res.total);
      } catch (err) {
        setError(getErrorMessage(err, "Unable to load service job cards."));
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  const loadJobDetails = useCallback(
    async (accessToken: string, job: ServiceJob) => {
      setSelectedJob(job);
      setNextStatus(job.current_status);
      setStatusNote("");
      setDetailLoading(true);
      try {
        const [historyRes, diagnosisRes] = await Promise.all([
          serviceFlowService
            .listJobStatusHistory(accessToken, job.job_id)
            .catch(() => ({ items: [], total: 0, page: 1, page_size: 50 })),
          serviceFlowService
            .listDiagnoses(accessToken, job.job_id)
            .catch(() => ({ items: [], total: 0, page: 1, page_size: 20 })),
        ]);
        // Sort chronologically (oldest → newest) for the timeline display
        const chronological = [...historyRes.items].sort(
          (a, b) =>
            new Date(a.changed_at).getTime() - new Date(b.changed_at).getTime(),
        );
        setHistory(chronological);
        setDiagnoses(diagnosisRes.items);
      } finally {
        setDetailLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    const storedToken = getStoredAccessToken();
    const storedUser = getStoredAuthUser();
    const roles = storedUser?.roles ?? [];
    let cancelled = false;

    void (async () => {
      if (!cancelled) {
        setToken(storedToken);
        setCanUpdateStatus(
          roles.includes("MANAGER") || roles.includes("TECHNICIAN"),
        );
        setAuthChecked(true);
      }
      if (storedToken && !cancelled) {
        await loadJobs(storedToken, { page: 1 });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [loadJobs]);

  function handleSearchSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = searchInput.trim();
    setSearchQuery(trimmed);
    setPage(1);
    if (token) {
      void loadJobs(token, {
        search: trimmed,
        status: statusFilter,
        type: typeFilter,
        page: 1,
      });
    }
  }

  async function handleStatusUpdate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || !selectedJob) return;

    setUpdatingStatus(true);
    setBanner(null);
    try {
      const updated = await serviceFlowService.changeJobStatus(
        token,
        selectedJob.job_id,
        {
          new_status: nextStatus,
          change_note: statusNote.trim() || null,
        },
      );
      setBanner({
        kind: "success",
        text: `${updated.job_number} updated to ${formatLabel(updated.current_status)}.`,
      });
      await loadJobs(token, {
        search: searchQuery,
        status: statusFilter,
        type: typeFilter,
        page,
      });
      await loadJobDetails(token, updated);
    } catch (err) {
      setBanner({
        kind: "error",
        text: getErrorMessage(err, "Unable to update job status."),
      });
    } finally {
      setUpdatingStatus(false);
    }
  }

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <DashboardShell>
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-xs font-medium text-[#475569]">
              Job Tracking, Diagnosis &amp; Status History · M4-04 / M4-05 / M4-06
            </p>
            <h1 className="text-2xl font-bold tracking-tight text-[#0F172A]">
              Job Cards
            </h1>
          </div>
          <Link
            href="/service-requests"
            className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-white px-3.5 py-2 text-sm font-semibold text-[#0F172A] hover:bg-[#EDF4FA]"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Service Requests
          </Link>
        </div>

        {banner ? (
          <div
            role={banner.kind === "error" ? "alert" : "status"}
            className={`flex items-center justify-between gap-2 rounded-lg border px-4 py-3 text-sm ${
              banner.kind === "success"
                ? "border-[#BBF7D0] bg-[#DCFCE7] text-[#14532D]"
                : "border-[#FECACA] bg-[#FEE2E2] text-[#7F1D1D]"
            }`}
          >
            <span className="flex items-center gap-2">
              {banner.kind === "success" ? (
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
              ) : (
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              )}
              {banner.text}
            </span>
            <button
              type="button"
              onClick={() => setBanner(null)}
              aria-label="Dismiss notification"
              className="cursor-pointer rounded p-1 hover:bg-black/5"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        ) : null}

        {authChecked && !token ? (
          <div className="flex flex-col items-start gap-3 rounded-xl border border-[#CBD5E1] bg-white p-6">
            <h2 className="text-base font-semibold text-[#0F172A]">
              Staff Sign In Required
            </h2>
            <p className="text-sm text-[#475569]">
              Please sign in to inspect job cards, diagnoses, and status history.
            </p>
            <Link
              href="/login"
              className="inline-flex min-h-10 items-center rounded-lg bg-[#0369A1] px-4 py-2 text-sm font-semibold text-white hover:bg-[#075985]"
            >
              Go to Staff Sign In
            </Link>
          </div>
        ) : null}

        {token ? (
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            {/* List & Filters */}
            <div className="flex flex-col gap-4 lg:col-span-7">
              <form
                onSubmit={handleSearchSubmit}
                className="flex flex-wrap items-center gap-2 rounded-xl border border-[#CBD5E1] bg-white p-3"
              >
                <div className="relative min-w-48 flex-1">
                  <Search
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]"
                    aria-hidden="true"
                  />
                  <input
                    type="search"
                    value={searchInput}
                    onChange={(e) => setSearchInput(e.target.value)}
                    placeholder="Search job no, request no, customer, IMEI..."
                    className="min-h-10 w-full rounded-lg border border-[#CBD5E1] bg-white pl-9 pr-3 text-sm text-[#0F172A] focus:border-[#0369A1] focus:outline-none"
                  />
                </div>
                <select
                  aria-label="Filter by job status"
                  value={statusFilter}
                  onChange={(e) => {
                    const next = e.target.value as JobStatus | "";
                    setStatusFilter(next);
                    setPage(1);
                    void loadJobs(token, {
                      search: searchQuery,
                      status: next,
                      type: typeFilter,
                      page: 1,
                    });
                  }}
                  className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-2.5 text-sm text-[#0F172A]"
                >
                  <option value="">All statuses</option>
                  {JOB_STATUSES.map((s) => (
                    <option key={s} value={s}>
                      {formatLabel(s)}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Filter by job type"
                  value={typeFilter}
                  onChange={(e) => {
                    const next = e.target.value as ServiceCategory | "";
                    setTypeFilter(next);
                    setPage(1);
                    void loadJobs(token, {
                      search: searchQuery,
                      status: statusFilter,
                      type: next,
                      page: 1,
                    });
                  }}
                  className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-2.5 text-sm text-[#0F172A]"
                >
                  <option value="">All types</option>
                  {SERVICE_CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {formatLabel(c)}
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  className="min-h-10 cursor-pointer rounded-lg bg-[#0369A1] px-4 py-2 text-sm font-semibold text-white hover:bg-[#075985]"
                >
                  Filter
                </button>
                <button
                  type="button"
                  aria-label="Refresh job cards"
                  onClick={() =>
                    void loadJobs(token, {
                      search: searchQuery,
                      status: statusFilter,
                      type: typeFilter,
                      page,
                    })
                  }
                  className="inline-flex min-h-10 cursor-pointer items-center justify-center rounded-lg border border-[#CBD5E1] bg-white px-3 hover:bg-[#EDF4FA]"
                >
                  <RefreshCw className="h-4 w-4" aria-hidden="true" />
                </button>
              </form>

              {error ? (
                <div
                  role="alert"
                  className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEE2E2] p-3 text-sm text-[#7F1D1D]"
                >
                  <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                  {error}
                </div>
              ) : null}

              <div className="overflow-hidden rounded-xl border border-[#CBD5E1] bg-white">
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-sm">
                    <thead className="border-b border-[#CBD5E1] bg-[#F1F5F9] text-xs font-semibold uppercase tracking-wide text-[#475569]">
                      <tr>
                        <th className="px-4 py-3">Job Card</th>
                        <th className="px-4 py-3">Mode / Priority</th>
                        <th className="px-4 py-3">Status</th>
                        <th className="px-4 py-3 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E2E8F0]">
                      {loading ? (
                        <tr>
                          <td colSpan={4} className="px-4 py-8 text-center text-[#475569]">
                            <span className="inline-flex items-center gap-2">
                              <Loader2 className="h-4 w-4 animate-spin text-[#0369A1]" />
                              Loading job cards...
                            </span>
                          </td>
                        </tr>
                      ) : jobs.length > 0 ? (
                        jobs.map((job) => (
                          <tr
                            key={job.job_id}
                            className={
                              selectedJob?.job_id === job.job_id
                                ? "bg-[#E0F2FE]/60"
                                : "hover:bg-[#F8FAFC]"
                            }
                          >
                            <td className="px-4 py-3">
                              <p className="font-mono text-xs font-semibold text-[#0369A1]">
                                {job.job_number}
                              </p>
                              <p className="text-xs text-[#475569]">
                                {formatLabel(job.job_type)}
                              </p>
                            </td>
                            <td className="px-4 py-3 text-xs text-[#334155]">
                              {formatLabel(job.service_mode)} · {formatLabel(job.priority)}
                            </td>
                            <td className="px-4 py-3">
                              <span
                                className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium ${statusBadgeClass(job.current_status)}`}
                              >
                                {formatLabel(job.current_status)}
                              </span>
                            </td>
                            <td className="px-4 py-3 text-right">
                              <button
                                type="button"
                                onClick={() => void loadJobDetails(token, job)}
                                className="cursor-pointer rounded-md border border-[#CBD5E1] bg-white px-3 py-1 text-xs font-semibold text-[#0369A1] hover:bg-[#E0F2FE]"
                              >
                                View
                              </button>
                            </td>
                          </tr>
                        ))
                      ) : (
                        <tr>
                          <td colSpan={4} className="px-4 py-8 text-center text-[#475569]">
                            No job cards found matching your filters.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>

                <div className="flex items-center justify-between border-t border-[#E2E8F0] px-4 py-2.5 text-xs text-[#475569]">
                  <span>
                    Page {page} of {totalPages} ({total} records)
                  </span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={page <= 1 || loading}
                      onClick={() => {
                        const prev = page - 1;
                        setPage(prev);
                        void loadJobs(token, {
                          search: searchQuery,
                          status: statusFilter,
                          type: typeFilter,
                          page: prev,
                        });
                      }}
                      className="cursor-pointer rounded border border-[#CBD5E1] px-2.5 py-1 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      disabled={page >= totalPages || loading}
                      onClick={() => {
                        const next = page + 1;
                        setPage(next);
                        void loadJobs(token, {
                          search: searchQuery,
                          status: statusFilter,
                          type: typeFilter,
                          page: next,
                        });
                      }}
                      className="cursor-pointer rounded border border-[#CBD5E1] px-2.5 py-1 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      Next
                    </button>
                  </div>
                </div>
              </div>
            </div>

            {/* Job Detail + Timeline + Diagnosis */}
            <div className="lg:col-span-5">
              {selectedJob ? (
                <div className="flex flex-col gap-4 rounded-xl border border-[#CBD5E1] bg-white p-5">
                  <div className="flex items-start justify-between gap-2 border-b border-[#E2E8F0] pb-3">
                    <div>
                      <p className="font-mono text-xs font-semibold text-[#0369A1]">
                        {selectedJob.job_number}
                      </p>
                      <h2 className="text-lg font-bold text-[#0F172A]">
                        {formatLabel(selectedJob.job_type)}
                      </h2>
                      <p className="text-xs text-[#475569]">
                        Received {formatDateTime(selectedJob.received_at)}
                      </p>
                    </div>
                    <span
                      className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium ${statusBadgeClass(selectedJob.current_status)}`}
                    >
                      {formatLabel(selectedJob.current_status)}
                    </span>
                  </div>

                  <dl className="grid grid-cols-2 gap-3 text-xs">
                    <div>
                      <dt className="text-[#64748B]">Service Mode</dt>
                      <dd className="font-medium text-[#0F172A]">
                        {formatLabel(selectedJob.service_mode)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#64748B]">Priority</dt>
                      <dd className="font-medium text-[#0F172A]">
                        {formatLabel(selectedJob.priority)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#64748B]">Estimated Cost</dt>
                      <dd className="font-mono font-medium text-[#0F172A]">
                        {formatLkr(selectedJob.estimated_cost)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#64748B]">Final Cost</dt>
                      <dd className="font-mono font-medium text-[#0F172A]">
                        {formatLkr(selectedJob.final_cost)}
                      </dd>
                    </div>
                    {selectedJob.notes ? (
                      <div className="col-span-2">
                        <dt className="text-[#64748B]">Notes</dt>
                        <dd className="mt-0.5 whitespace-pre-wrap rounded-lg bg-[#F8FAFC] p-2.5 text-[#0F172A]">
                          {selectedJob.notes}
                        </dd>
                      </div>
                    ) : null}
                  </dl>

                  {/* Role-appropriate status update form */}
                  {canUpdateStatus ? (
                    <form
                      onSubmit={(e) => void handleStatusUpdate(e)}
                      className="flex flex-col gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs"
                    >
                      <p className="font-semibold text-[#0F172A]">Update Status</p>
                      <select
                        aria-label="New job status"
                        value={nextStatus}
                        onChange={(e) => setNextStatus(e.target.value as JobStatus)}
                        className="min-h-9 rounded border border-[#CBD5E1] bg-white px-2.5 text-[#0F172A]"
                      >
                        {JOB_STATUSES.map((s) => (
                          <option key={s} value={s}>
                            {formatLabel(s)}
                          </option>
                        ))}
                      </select>
                      <input
                        type="text"
                        placeholder="Optional status change note..."
                        value={statusNote}
                        onChange={(e) => setStatusNote(e.target.value)}
                        className="min-h-9 rounded border border-[#CBD5E1] bg-white px-2.5 text-[#0F172A]"
                      />
                      <button
                        type="submit"
                        disabled={updatingStatus}
                        className="self-start cursor-pointer rounded-md bg-[#0369A1] px-3 py-1.5 font-semibold text-white hover:bg-[#075985] disabled:opacity-60"
                      >
                        {updatingStatus ? "Updating..." : "Save Status"}
                      </button>
                    </form>
                  ) : null}

                  {/* Diagnoses */}
                  <div className="border-t border-[#E2E8F0] pt-3">
                    <h3 className="mb-2 inline-flex items-center gap-1.5 text-sm font-semibold text-[#0F172A]">
                      <Stethoscope className="h-4 w-4 text-[#0369A1]" aria-hidden="true" />
                      Diagnosis ({diagnoses.length})
                    </h3>
                    {detailLoading ? (
                      <p className="text-xs text-[#64748B]">Loading diagnoses...</p>
                    ) : diagnoses.length > 0 ? (
                      <ul className="flex flex-col gap-2">
                        {diagnoses.map((d) => (
                          <li
                            key={d.diagnosis_id}
                            className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs"
                          >
                            <p className="font-semibold text-[#0F172A]">{d.findings}</p>
                            {d.work_performed ? (
                              <p className="mt-1 text-[#334155]">
                                Work: {d.work_performed}
                              </p>
                            ) : null}
                            <p className="mt-1 text-[#64748B]">
                              {formatDateTime(d.diagnosed_at)}
                            </p>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="rounded-lg border border-dashed border-[#CBD5E1] p-3 text-xs text-[#64748B]">
                        No diagnosis recorded yet.
                      </p>
                    )}
                  </div>

                  {/* Chronological Status History Timeline */}
                  <div className="border-t border-[#E2E8F0] pt-3">
                    <h3 className="mb-2 inline-flex items-center gap-1.5 text-sm font-semibold text-[#0F172A]">
                      <Clock className="h-4 w-4 text-[#0369A1]" aria-hidden="true" />
                      Status History Timeline ({history.length})
                    </h3>
                    {detailLoading ? (
                      <p className="text-xs text-[#64748B]">Loading timeline...</p>
                    ) : history.length > 0 ? (
                      <ol className="relative ml-2 flex flex-col gap-3 border-l-2 border-[#CBD5E1] pl-4 text-xs">
                        {history.map((entry) => (
                          <li key={entry.history_id} className="relative">
                            <span
                              className="absolute -left-[21px] top-1 h-2.5 w-2.5 rounded-full bg-[#0369A1]"
                              aria-hidden="true"
                            />
                            <p className="font-semibold text-[#0F172A]">
                              {entry.previous_status
                                ? `${formatLabel(entry.previous_status)} → ${formatLabel(entry.new_status)}`
                                : formatLabel(entry.new_status)}
                            </p>
                            {entry.change_note ? (
                              <p className="text-[#334155]">{entry.change_note}</p>
                            ) : null}
                            <p className="text-[#64748B]">
                              {formatDateTime(entry.changed_at)}
                            </p>
                          </li>
                        ))}
                      </ol>
                    ) : (
                      <p className="rounded-lg border border-dashed border-[#CBD5E1] p-3 text-xs text-[#64748B]">
                        No status changes recorded yet.
                      </p>
                    )}
                  </div>
                </div>
              ) : (
                <div className="flex h-full min-h-56 flex-col items-center justify-center rounded-xl border border-dashed border-[#CBD5E1] bg-white p-6 text-center">
                  <p className="text-sm font-semibold text-[#0F172A]">
                    Select a job card
                  </p>
                  <p className="mt-1 text-xs text-[#64748B]">
                    View estimate, final cost, diagnosis records, and the
                    chronological status history timeline.
                  </p>
                </div>
              )}
            </div>
          </div>
        ) : null}
      </div>
    </DashboardShell>
  );
}
