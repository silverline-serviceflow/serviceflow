"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  ClipboardPlus,
  Loader2,
  RefreshCw,
  Search,
  X,
} from "lucide-react";

import { DashboardShell } from "@/components/layout/dashboard-shell";
import { ApiClientError } from "@/services/api-client";
import {
  getStoredAccessToken,
  getStoredAuthUser,
} from "@/services/auth-service";
import { customerService } from "@/services/customer-service";
import { serviceFlowService } from "@/services/service-flow-service";
import type { Customer, Device } from "@/types/customer";
import {
  JOB_PRIORITIES,
  REQUEST_CHANNELS,
  REQUEST_STATUSES,
  SERVICE_CATEGORIES,
  SERVICE_MODES,
  type JobPriority,
  type RequestChannel,
  type RequestStatus,
  type ReviewableRequestStatus,
  type ServiceCategory,
  type ServiceJob,
  type ServiceMode,
  type ServiceRequest,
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

function getErrorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiClientError ? error.message : fallback;
}

function statusBadgeClass(status: RequestStatus): string {
  switch (status) {
    case "NEW":
      return "bg-[#E0F2FE] text-[#075985]";
    case "UNDER_REVIEW":
      return "bg-[#FEF3C7] text-[#92400E]";
    case "CONVERTED":
      return "bg-[#DCFCE7] text-[#14532D]";
    case "REJECTED":
    case "CANCELLED":
      return "bg-[#FEE2E2] text-[#7F1D1D]";
  }
}

export function ServiceRequestsWorkspace() {
  const [token, setToken] = useState<string | null>(null);
  const [isManager, setIsManager] = useState(false);
  const [canCreateIntake, setCanCreateIntake] = useState(false);
  const [authChecked, setAuthChecked] = useState(false);

  const [banner, setBanner] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  // List & filters
  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<RequestStatus | "">("");
  const [categoryFilter, setCategoryFilter] = useState<ServiceCategory | "">("");
  const [page, setPage] = useState(1);
  const [requests, setRequests] = useState<ServiceRequest[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Detail state
  const [selectedRequest, setSelectedRequest] = useState<ServiceRequest | null>(null);
  const [linkedJobs, setLinkedJobs] = useState<ServiceJob[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);

  // Intake form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [customerDevices, setCustomerDevices] = useState<Device[]>([]);
  const [selectedCustomerId, setSelectedCustomerId] = useState("");
  const [selectedDeviceId, setSelectedDeviceId] = useState("");
  const [serviceCategory, setServiceCategory] = useState<ServiceCategory>("MOBILE_REPAIR");
  const [requestChannel, setRequestChannel] = useState<RequestChannel>("WALK_IN");
  const [reportedIssue, setReportedIssue] = useState("");
  const [serviceAddress, setServiceAddress] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [formSaving, setFormSaving] = useState(false);

  // Convert-to-job modal state (MANAGER only)
  const [showConvertModal, setShowConvertModal] = useState(false);
  const [jobType, setJobType] = useState<ServiceCategory>("MOBILE_REPAIR");
  const [serviceMode, setServiceMode] = useState<ServiceMode>("IN_STORE");
  const [priority, setPriority] = useState<JobPriority>("NORMAL");
  const [estimatedCost, setEstimatedCost] = useState("");
  const [jobNotes, setJobNotes] = useState("");
  const [convertError, setConvertError] = useState<string | null>(null);
  const [converting, setConverting] = useState(false);

  const loadRequests = useCallback(
    async (
      accessToken: string,
      opts: {
        search?: string;
        status?: RequestStatus | "";
        category?: ServiceCategory | "";
        page?: number;
      } = {},
    ) => {
      setLoading(true);
      setError(null);
      try {
        const res = await serviceFlowService.listRequests(accessToken, {
          search: opts.search || undefined,
          request_status: opts.status || undefined,
          service_category: opts.category || undefined,
          page: opts.page ?? 1,
          page_size: PAGE_SIZE,
        });
        setRequests(res.items);
        setTotal(res.total);
      } catch (err) {
        setError(getErrorMessage(err, "Unable to load service requests."));
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  const loadRequestDetails = useCallback(
    async (accessToken: string, req: ServiceRequest) => {
      setSelectedRequest(req);
      setDetailLoading(true);
      try {
        const jobsRes = await serviceFlowService
          .listRequestJobs(accessToken, req.request_id)
          .catch(() => ({ items: [], total: 0, page: 1, page_size: 20 }));
        setLinkedJobs(jobsRes.items);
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
        setIsManager(roles.includes("MANAGER"));
        setCanCreateIntake(
          roles.includes("MANAGER") || roles.includes("FRONT_DESK"),
        );
        setAuthChecked(true);
      }
      if (storedToken && !cancelled) {
        await loadRequests(storedToken, { page: 1 });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [loadRequests]);

  async function openCreateModal() {
    if (!token) return;
    setFormError(null);
    setSelectedCustomerId("");
    setSelectedDeviceId("");
    setCustomerDevices([]);
    setReportedIssue("");
    setServiceAddress("");
    setShowCreateForm(true);
    try {
      const res = await customerService.listCustomers(token, {
        page: 1,
        page_size: 100,
      });
      setCustomers(res.items);
    } catch (err) {
      setFormError(getErrorMessage(err, "Unable to load customers list."));
    }
  }

  async function handleCustomerSelect(customerId: string) {
    setSelectedCustomerId(customerId);
    setSelectedDeviceId("");
    setCustomerDevices([]);
    if (!token || !customerId) return;
    try {
      const res = await customerService.listCustomerDevices(token, customerId, {
        page: 1,
        page_size: 50,
      });
      setCustomerDevices(res.items);
    } catch {
      setCustomerDevices([]);
    }
  }

  async function handleCreateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;

    if (!selectedCustomerId) {
      setFormError("Please select an existing customer.");
      return;
    }
    if (!reportedIssue.trim()) {
      setFormError("Reported issue description is required.");
      return;
    }

    setFormSaving(true);
    setFormError(null);
    try {
      const created = await serviceFlowService.createRequest(token, {
        customer_id: selectedCustomerId,
        device_id: selectedDeviceId || null,
        service_category: serviceCategory,
        request_channel: requestChannel,
        reported_issue: reportedIssue.trim(),
        service_address: serviceAddress.trim() || null,
      });
      setShowCreateForm(false);
      setBanner({
        kind: "success",
        text: `Recorded service request ${created.request_number}.`,
      });
      await loadRequests(token, {
        search: searchQuery,
        status: statusFilter,
        category: categoryFilter,
        page: 1,
      });
      setPage(1);
      await loadRequestDetails(token, created);
    } catch (err) {
      setFormError(getErrorMessage(err, "Unable to create service request."));
    } finally {
      setFormSaving(false);
    }
  }

  async function handleReviewStatus(newStatus: ReviewableRequestStatus) {
    if (!token || !selectedRequest) return;
    setActionBusy(true);
    setBanner(null);
    try {
      const updated = await serviceFlowService.reviewRequest(
        token,
        selectedRequest.request_id,
        newStatus,
      );
      const nextRequest: ServiceRequest = {
        ...selectedRequest,
        request_status: updated.request_status,
      };
      setSelectedRequest(nextRequest);
      setBanner({
        kind: "success",
        text: `${updated.request_number} marked as ${formatLabel(updated.request_status)}.`,
      });
      await loadRequests(token, {
        search: searchQuery,
        status: statusFilter,
        category: categoryFilter,
        page,
      });
    } catch (err) {
      setBanner({
        kind: "error",
        text: getErrorMessage(err, "Unable to update request status."),
      });
    } finally {
      setActionBusy(false);
    }
  }

  function openConvertModal() {
    if (!selectedRequest) return;
    setJobType(selectedRequest.service_category);
    setServiceMode(
      selectedRequest.service_category.includes("INSTALLATION")
        ? "ON_SITE"
        : "IN_STORE",
    );
    setPriority("NORMAL");
    setEstimatedCost("");
    setJobNotes("");
    setConvertError(null);
    setShowConvertModal(true);
  }

  async function handleConvertSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || !selectedRequest) return;

    setConverting(true);
    setConvertError(null);
    try {
      const createdJob = await serviceFlowService.createJobFromRequest(
        token,
        selectedRequest.request_id,
        {
          job_type: jobType,
          service_mode: serviceMode,
          priority,
          estimated_cost: estimatedCost.trim() ? Number(estimatedCost.trim()) : null,
          notes: jobNotes.trim() || null,
        },
      );
      setShowConvertModal(false);
      setBanner({
        kind: "success",
        text: `Created job card ${createdJob.job_number} from ${selectedRequest.request_number}.`,
      });
      const updatedReq: ServiceRequest = {
        ...selectedRequest,
        request_status: "CONVERTED",
      };
      await loadRequests(token, {
        search: searchQuery,
        status: statusFilter,
        category: categoryFilter,
        page,
      });
      await loadRequestDetails(token, updatedReq);
    } catch (err) {
      setConvertError(getErrorMessage(err, "Unable to convert request to job card."));
    } finally {
      setConverting(false);
    }
  }

  function handleSearchSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = searchInput.trim();
    setSearchQuery(trimmed);
    setPage(1);
    if (token) {
      void loadRequests(token, {
        search: trimmed,
        status: statusFilter,
        category: categoryFilter,
        page: 1,
      });
    }
  }

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <DashboardShell>
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-xs font-medium text-[#475569]">
              Service Intake · M4-03 / M4-04
            </p>
            <h1 className="text-2xl font-bold tracking-tight text-[#0F172A]">
              Service Requests
            </h1>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/service-jobs"
              className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-white px-3.5 py-2 text-sm font-semibold text-[#0F172A] hover:bg-[#EDF4FA]"
            >
              Job Cards
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            {token && canCreateIntake ? (
              <button
                type="button"
                onClick={() => void openCreateModal()}
                className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-lg bg-[#0369A1] px-4 py-2 text-sm font-semibold text-white hover:bg-[#075985]"
              >
                <ClipboardPlus className="h-4 w-4" aria-hidden="true" />
                New Request
              </button>
            ) : null}
          </div>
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
              Please sign in to view or record internal service requests.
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
                    placeholder="Search request no, customer, phone, IMEI..."
                    className="min-h-10 w-full rounded-lg border border-[#CBD5E1] bg-white pl-9 pr-3 text-sm text-[#0F172A] focus:border-[#0369A1] focus:outline-none"
                  />
                </div>
                <select
                  aria-label="Filter by status"
                  value={statusFilter}
                  onChange={(e) => {
                    const next = e.target.value as RequestStatus | "";
                    setStatusFilter(next);
                    setPage(1);
                    void loadRequests(token, {
                      search: searchQuery,
                      status: next,
                      category: categoryFilter,
                      page: 1,
                    });
                  }}
                  className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-2.5 text-sm text-[#0F172A]"
                >
                  <option value="">All statuses</option>
                  {REQUEST_STATUSES.map((s) => (
                    <option key={s} value={s}>
                      {formatLabel(s)}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Filter by category"
                  value={categoryFilter}
                  onChange={(e) => {
                    const next = e.target.value as ServiceCategory | "";
                    setCategoryFilter(next);
                    setPage(1);
                    void loadRequests(token, {
                      search: searchQuery,
                      status: statusFilter,
                      category: next,
                      page: 1,
                    });
                  }}
                  className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-2.5 text-sm text-[#0F172A]"
                >
                  <option value="">All categories</option>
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
                  aria-label="Refresh service requests"
                  onClick={() =>
                    void loadRequests(token, {
                      search: searchQuery,
                      status: statusFilter,
                      category: categoryFilter,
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
                        <th className="px-4 py-3">Request</th>
                        <th className="px-4 py-3">Category</th>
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
                              Loading service requests...
                            </span>
                          </td>
                        </tr>
                      ) : requests.length > 0 ? (
                        requests.map((req) => (
                          <tr
                            key={req.request_id}
                            className={
                              selectedRequest?.request_id === req.request_id
                                ? "bg-[#E0F2FE]/60"
                                : "hover:bg-[#F8FAFC]"
                            }
                          >
                            <td className="px-4 py-3">
                              <p className="font-mono text-xs font-semibold text-[#0369A1]">
                                {req.request_number}
                              </p>
                              <p className="line-clamp-1 text-xs text-[#475569]">
                                {req.reported_issue}
                              </p>
                            </td>
                            <td className="px-4 py-3 text-xs text-[#334155]">
                              {formatLabel(req.service_category)}
                            </td>
                            <td className="px-4 py-3">
                              <span
                                className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium ${statusBadgeClass(req.request_status)}`}
                              >
                                {formatLabel(req.request_status)}
                              </span>
                            </td>
                            <td className="px-4 py-3 text-right">
                              <button
                                type="button"
                                onClick={() => void loadRequestDetails(token, req)}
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
                            No service requests found matching your filters.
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
                        void loadRequests(token, {
                          search: searchQuery,
                          status: statusFilter,
                          category: categoryFilter,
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
                        void loadRequests(token, {
                          search: searchQuery,
                          status: statusFilter,
                          category: categoryFilter,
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

            {/* Detail Panel */}
            <div className="lg:col-span-5">
              {selectedRequest ? (
                <div className="flex flex-col gap-4 rounded-xl border border-[#CBD5E1] bg-white p-5">
                  <div className="flex items-start justify-between gap-2 border-b border-[#E2E8F0] pb-3">
                    <div>
                      <p className="font-mono text-xs font-semibold text-[#0369A1]">
                        {selectedRequest.request_number}
                      </p>
                      <h2 className="text-lg font-bold text-[#0F172A]">
                        {formatLabel(selectedRequest.service_category)}
                      </h2>
                      <p className="text-xs text-[#475569]">
                        Requested {formatDateTime(selectedRequest.requested_at)}
                      </p>
                    </div>
                    <span
                      className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium ${statusBadgeClass(selectedRequest.request_status)}`}
                    >
                      {formatLabel(selectedRequest.request_status)}
                    </span>
                  </div>

                  <dl className="grid grid-cols-2 gap-3 text-xs">
                    <div>
                      <dt className="text-[#64748B]">Channel</dt>
                      <dd className="font-medium text-[#0F172A]">
                        {formatLabel(selectedRequest.request_channel)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#64748B]">Device Linked</dt>
                      <dd className="font-medium text-[#0F172A]">
                        {selectedRequest.device_id ? "Yes" : "No (optional)"}
                      </dd>
                    </div>
                    <div className="col-span-2">
                      <dt className="text-[#64748B]">Reported Issue</dt>
                      <dd className="mt-0.5 whitespace-pre-wrap rounded-lg bg-[#F8FAFC] p-2.5 text-[#0F172A]">
                        {selectedRequest.reported_issue}
                      </dd>
                    </div>
                    {selectedRequest.service_address ? (
                      <div className="col-span-2">
                        <dt className="text-[#64748B]">Service Address</dt>
                        <dd className="font-medium text-[#0F172A]">
                          {selectedRequest.service_address}
                        </dd>
                      </div>
                    ) : null}
                  </dl>

                  {/* Manager-only Review & Convert actions */}
                  {isManager && selectedRequest.request_status !== "CONVERTED" ? (
                    <div className="flex flex-col gap-2 border-t border-[#E2E8F0] pt-3">
                      <p className="text-xs font-semibold text-[#334155]">
                        Manager Actions
                      </p>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={actionBusy}
                          onClick={openConvertModal}
                          className="cursor-pointer rounded-lg bg-[#0369A1] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#075985] disabled:opacity-50"
                        >
                          Convert to Job Card
                        </button>
                        <button
                          type="button"
                          disabled={actionBusy}
                          onClick={() => void handleReviewStatus("UNDER_REVIEW")}
                          className="cursor-pointer rounded-lg border border-[#CBD5E1] bg-white px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-50"
                        >
                          Mark Under Review
                        </button>
                        <button
                          type="button"
                          disabled={actionBusy}
                          onClick={() => void handleReviewStatus("REJECTED")}
                          className="cursor-pointer rounded-lg border border-[#FECACA] bg-white px-3 py-1.5 text-xs font-medium text-[#991B1B] hover:bg-[#FEE2E2] disabled:opacity-50"
                        >
                          Reject
                        </button>
                        <button
                          type="button"
                          disabled={actionBusy}
                          onClick={() => void handleReviewStatus("CANCELLED")}
                          className="cursor-pointer rounded-lg border border-[#FECACA] bg-white px-3 py-1.5 text-xs font-medium text-[#991B1B] hover:bg-[#FEE2E2] disabled:opacity-50"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : null}

                  {/* Linked Jobs */}
                  <div className="border-t border-[#E2E8F0] pt-3">
                    <h3 className="mb-2 text-sm font-semibold text-[#0F172A]">
                      Linked Job Cards ({linkedJobs.length})
                    </h3>
                    {detailLoading ? (
                      <p className="text-xs text-[#64748B]">Loading linked jobs...</p>
                    ) : linkedJobs.length > 0 ? (
                      <ul className="flex flex-col gap-2">
                        {linkedJobs.map((job) => (
                          <li
                            key={job.job_id}
                            className="flex items-center justify-between rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs"
                          >
                            <div>
                              <p className="font-mono font-semibold text-[#0369A1]">
                                {job.job_number}
                              </p>
                              <p className="text-[#475569]">
                                {formatLabel(job.service_mode)} · {formatLabel(job.priority)}
                              </p>
                            </div>
                            <Link
                              href="/service-jobs"
                              className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1 font-medium text-[#0369A1] hover:bg-[#E0F2FE]"
                            >
                              {formatLabel(job.current_status)}
                            </Link>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="rounded-lg border border-dashed border-[#CBD5E1] p-3 text-xs text-[#64748B]">
                        No job card created from this request yet.
                      </p>
                    )}
                  </div>
                </div>
              ) : (
                <div className="flex h-full min-h-56 flex-col items-center justify-center rounded-xl border border-dashed border-[#CBD5E1] bg-white p-6 text-center">
                  <p className="text-sm font-semibold text-[#0F172A]">
                    Select a service request
                  </p>
                  <p className="mt-1 text-xs text-[#64748B]">
                    Inspect reported issue details, linked job cards, and
                    permitted review actions.
                  </p>
                </div>
              )}
            </div>
          </div>
        ) : null}

        {/* NEW SERVICE REQUEST MODAL */}
        {showCreateForm ? (
          <div
            role="dialog"
            aria-modal="true"
            aria-label="New service request"
            className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
          >
            <form
              onSubmit={(e) => void handleCreateSubmit(e)}
              className="flex w-full max-w-lg flex-col gap-3 rounded-xl border border-[#CBD5E1] bg-white p-6 shadow-xl"
            >
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
                <h2 className="text-lg font-bold text-[#0F172A]">
                  Record Service Request
                </h2>
                <button
                  type="button"
                  onClick={() => setShowCreateForm(false)}
                  aria-label="Close service request form"
                  className="cursor-pointer rounded p-1 text-[#475569] hover:bg-[#F1F5F9]"
                >
                  <X className="h-5 w-5" aria-hidden="true" />
                </button>
              </div>

              {formError ? (
                <div
                  role="alert"
                  className="rounded-lg border border-[#FECACA] bg-[#FEE2E2] p-3 text-xs text-[#7F1D1D]"
                >
                  {formError}
                </div>
              ) : null}

              <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                Customer *
                <select
                  required
                  value={selectedCustomerId}
                  onChange={(e) => void handleCustomerSelect(e.target.value)}
                  className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-3 text-sm text-[#0F172A]"
                >
                  <option value="">Select existing customer...</option>
                  {customers.map((c) => (
                    <option key={c.customer_id} value={c.customer_id}>
                      {c.customer_code} — {c.full_name} ({c.phone_primary})
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                Device (Optional)
                <select
                  value={selectedDeviceId}
                  onChange={(e) => setSelectedDeviceId(e.target.value)}
                  disabled={!selectedCustomerId}
                  className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-3 text-sm text-[#0F172A] disabled:bg-[#F8FAFC]"
                >
                  <option value="">No device / not applicable</option>
                  {customerDevices.map((d) => (
                    <option key={d.device_id} value={d.device_id}>
                      {[d.device_type, d.brand, d.model, d.serial_imei]
                        .filter(Boolean)
                        .join(" · ")}
                    </option>
                  ))}
                </select>
              </label>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                  Service Category *
                  <select
                    value={serviceCategory}
                    onChange={(e) =>
                      setServiceCategory(e.target.value as ServiceCategory)
                    }
                    className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-3 text-sm text-[#0F172A]"
                  >
                    {SERVICE_CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {formatLabel(c)}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                  Request Channel *
                  <select
                    value={requestChannel}
                    onChange={(e) =>
                      setRequestChannel(e.target.value as RequestChannel)
                    }
                    className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-3 text-sm text-[#0F172A]"
                  >
                    {REQUEST_CHANNELS.map((ch) => (
                      <option key={ch} value={ch}>
                        {formatLabel(ch)}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                Reported Issue *
                <textarea
                  required
                  rows={3}
                  value={reportedIssue}
                  onChange={(e) => setReportedIssue(e.target.value)}
                  placeholder="Describe the fault or installation request..."
                  className="rounded-lg border border-[#CBD5E1] px-3 py-2 text-sm text-[#0F172A] focus:border-[#0369A1] focus:outline-none"
                />
              </label>

              <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                Service Address (Optional — for field visits)
                <input
                  type="text"
                  value={serviceAddress}
                  onChange={(e) => setServiceAddress(e.target.value)}
                  className="min-h-10 rounded-lg border border-[#CBD5E1] px-3 text-sm text-[#0F172A] focus:border-[#0369A1] focus:outline-none"
                />
              </label>

              <div className="mt-2 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowCreateForm(false)}
                  className="min-h-10 cursor-pointer rounded-lg border border-[#CBD5E1] bg-white px-4 py-2 text-sm font-medium text-[#475569]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={formSaving}
                  className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-lg bg-[#0369A1] px-4 py-2 text-sm font-semibold text-white hover:bg-[#075985] disabled:opacity-60"
                >
                  {formSaving ? "Saving..." : "Submit Request"}
                </button>
              </div>
            </form>
          </div>
        ) : null}

        {/* CONVERT TO JOB CARD MODAL (MANAGER ONLY) */}
        {showConvertModal && selectedRequest ? (
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Convert request to job card"
            className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
          >
            <form
              onSubmit={(e) => void handleConvertSubmit(e)}
              className="flex w-full max-w-md flex-col gap-3 rounded-xl border border-[#CBD5E1] bg-white p-6 shadow-xl"
            >
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
                <h2 className="text-lg font-bold text-[#0F172A]">
                  Create Job Card ({selectedRequest.request_number})
                </h2>
                <button
                  type="button"
                  onClick={() => setShowConvertModal(false)}
                  aria-label="Close convert modal"
                  className="cursor-pointer rounded p-1 text-[#475569]"
                >
                  <X className="h-5 w-5" aria-hidden="true" />
                </button>
              </div>

              {convertError ? (
                <div
                  role="alert"
                  className="rounded-lg border border-[#FECACA] bg-[#FEE2E2] p-3 text-xs text-[#7F1D1D]"
                >
                  {convertError}
                </div>
              ) : null}

              <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                Job Type
                <select
                  value={jobType}
                  onChange={(e) => setJobType(e.target.value as ServiceCategory)}
                  className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-3 text-sm"
                >
                  {SERVICE_CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {formatLabel(c)}
                    </option>
                  ))}
                </select>
              </label>

              <div className="grid grid-cols-2 gap-3">
                <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                  Service Mode
                  <select
                    value={serviceMode}
                    onChange={(e) => setServiceMode(e.target.value as ServiceMode)}
                    className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-3 text-sm"
                  >
                    {SERVICE_MODES.map((m) => (
                      <option key={m} value={m}>
                        {formatLabel(m)}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                  Priority
                  <select
                    value={priority}
                    onChange={(e) => setPriority(e.target.value as JobPriority)}
                    className="min-h-10 rounded-lg border border-[#CBD5E1] bg-white px-3 text-sm"
                  >
                    {JOB_PRIORITIES.map((p) => (
                      <option key={p} value={p}>
                        {formatLabel(p)}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                Estimated Cost (LKR, optional)
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={estimatedCost}
                  onChange={(e) => setEstimatedCost(e.target.value)}
                  className="min-h-10 rounded-lg border border-[#CBD5E1] px-3 font-mono text-sm"
                />
              </label>

              <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                Notes (Optional)
                <textarea
                  rows={2}
                  value={jobNotes}
                  onChange={(e) => setJobNotes(e.target.value)}
                  className="rounded-lg border border-[#CBD5E1] px-3 py-2 text-sm"
                />
              </label>

              <div className="mt-2 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowConvertModal(false)}
                  className="min-h-10 cursor-pointer rounded-lg border border-[#CBD5E1] bg-white px-4 py-2 text-sm font-medium text-[#475569]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={converting}
                  className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-lg bg-[#0369A1] px-4 py-2 text-sm font-semibold text-white hover:bg-[#075985] disabled:opacity-60"
                >
                  {converting ? "Creating..." : "Create Job Card"}
                </button>
              </div>
            </form>
          </div>
        ) : null}
      </div>
    </DashboardShell>
  );
}
