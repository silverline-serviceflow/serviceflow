"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  Edit3,
  History,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  Smartphone,
  UserPlus,
  Users,
  X,
} from "lucide-react";

import { DashboardShell } from "@/components/layout/dashboard-shell";
import { ApiClientError } from "@/services/api-client";
import { getStoredAccessToken } from "@/services/auth-service";
import { customerService } from "@/services/customer-service";
import type {
  Customer,
  CustomerCreateInput,
  Device,
  DeviceCreateInput,
  ServiceHistoryEntry,
} from "@/types/customer";

type ActiveTab = "customers" | "devices";

interface CustomerFormState {
  full_name: string;
  phone_primary: string;
  phone_secondary: string;
  email: string;
  address_line: string;
  city: string;
  allow_duplicate_phone: boolean;
}

interface DeviceFormState {
  device_type: string;
  brand: string;
  model: string;
  serial_imei: string;
  notes: string;
}

const EMPTY_CUSTOMER_FORM: CustomerFormState = {
  full_name: "",
  phone_primary: "",
  phone_secondary: "",
  email: "",
  address_line: "",
  city: "",
  allow_duplicate_phone: false,
};

const EMPTY_DEVICE_FORM: DeviceFormState = {
  device_type: "",
  brand: "",
  model: "",
  serial_imei: "",
  notes: "",
};

const PAGE_SIZE = 10;

function formatDate(iso?: string | null): string {
  if (!iso) return "—";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function formatLabel(value: string): string {
  return value
    .toLowerCase()
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function getErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiClientError) {
    return error.message;
  }
  return fallback;
}

export function CustomersWorkspace() {
  const [token, setToken] = useState<string | null>(null);
  const [authChecked, setAuthChecked] = useState(false);

  const [activeTab, setActiveTab] = useState<ActiveTab>("customers");
  const [banner, setBanner] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  // Customers state
  const [customerSearch, setCustomerSearch] = useState("");
  const [customerQuery, setCustomerQuery] = useState("");
  const [customerPage, setCustomerPage] = useState(1);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [customersTotal, setCustomersTotal] = useState(0);
  const [customersLoading, setCustomersLoading] = useState(false);
  const [customersError, setCustomersError] = useState<string | null>(null);

  // Selected customer detail state
  const [selectedCustomer, setSelectedCustomer] = useState<Customer | null>(null);
  const [customerDevices, setCustomerDevices] = useState<Device[]>([]);
  const [customerHistory, setCustomerHistory] = useState<ServiceHistoryEntry[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  // Customer create / edit form state
  const [showCustomerForm, setShowCustomerForm] = useState(false);
  const [editingCustomer, setEditingCustomer] = useState<Customer | null>(null);
  const [customerForm, setCustomerForm] = useState<CustomerFormState>(EMPTY_CUSTOMER_FORM);
  const [customerFormError, setCustomerFormError] = useState<string | null>(null);
  const [duplicatePhoneWarning, setDuplicatePhoneWarning] = useState(false);
  const [customerSaving, setCustomerSaving] = useState(false);

  // Device create / edit form state (inside customer detail)
  const [showDeviceForm, setShowDeviceForm] = useState(false);
  const [editingDevice, setEditingDevice] = useState<Device | null>(null);
  const [deviceForm, setDeviceForm] = useState<DeviceFormState>(EMPTY_DEVICE_FORM);
  const [deviceFormError, setDeviceFormError] = useState<string | null>(null);
  const [deviceSaving, setDeviceSaving] = useState(false);

  // Global devices lookup tab state
  const [deviceSearch, setDeviceSearch] = useState("");
  const [deviceQuery, setDeviceQuery] = useState("");
  const [devicePage, setDevicePage] = useState(1);
  const [devices, setDevices] = useState<Device[]>([]);
  const [devicesTotal, setDevicesTotal] = useState(0);
  const [devicesLoading, setDevicesLoading] = useState(false);
  const [devicesError, setDevicesError] = useState<string | null>(null);
  const [selectedDevice, setSelectedDevice] = useState<Device | null>(null);
  const [deviceHistory, setDeviceHistory] = useState<ServiceHistoryEntry[]>([]);
  const [deviceHistoryLoading, setDeviceHistoryLoading] = useState(false);
  const [deviceHistoryError, setDeviceHistoryError] = useState<string | null>(null);

  const loadCustomers = useCallback(
    async (accessToken: string, query: string, page: number) => {
      setCustomersLoading(true);
      setCustomersError(null);
      try {
        const res = await customerService.listCustomers(accessToken, {
          search: query || undefined,
          page,
          page_size: PAGE_SIZE,
        });
        setCustomers(res.items);
        setCustomersTotal(res.total);
      } catch (error) {
        setCustomersError(
          getErrorMessage(error, "Unable to load customer records from the API."),
        );
      } finally {
        setCustomersLoading(false);
      }
    },
    [],
  );

  const loadDevices = useCallback(
    async (accessToken: string, query: string, page: number) => {
      setDevicesLoading(true);
      setDevicesError(null);
      try {
        const res = await customerService.listDevices(accessToken, {
          search: query || undefined,
          page,
          page_size: PAGE_SIZE,
        });
        setDevices(res.items);
        setDevicesTotal(res.total);
      } catch (error) {
        setDevicesError(
          getErrorMessage(error, "Unable to load device records from the API."),
        );
      } finally {
        setDevicesLoading(false);
      }
    },
    [],
  );

  const loadCustomerDetails = useCallback(
    async (accessToken: string, customer: Customer) => {
      setSelectedCustomer(customer);
      setShowDeviceForm(false);
      setEditingDevice(null);
      setDetailLoading(true);
      setDetailError(null);
      try {
        const [devicesRes, historyRes] = await Promise.all([
          customerService.listCustomerDevices(accessToken, customer.customer_id),
          customerService
            .getCustomerServiceHistory(accessToken, customer.customer_id)
            .catch(() => ({ items: [], total: 0, page: 1, page_size: 20 })),
        ]);
        setCustomerDevices(devicesRes.items);
        setCustomerHistory(historyRes.items);
      } catch (error) {
        setDetailError(
          getErrorMessage(
            error,
            "Unable to load linked devices or service history.",
          ),
        );
      } finally {
        setDetailLoading(false);
      }
    },
    [],
  );

  const loadDeviceDetails = useCallback(
    async (accessToken: string, device: Device) => {
      setSelectedDevice(device);
      setDeviceHistoryLoading(true);
      setDeviceHistoryError(null);
      try {
        const res = await customerService.getDeviceServiceHistory(
          accessToken,
          device.device_id,
        );
        setDeviceHistory(res.items);
      } catch (error) {
        setDeviceHistory([]);
        setDeviceHistoryError(
          getErrorMessage(error, "Service history unavailable for this role."),
        );
      } finally {
        setDeviceHistoryLoading(false);
      }
    },
    [],
  );

  // Initial auth check + initial data fetch
  useEffect(() => {
    const storedToken = getStoredAccessToken();
    let cancelled = false;

    void (async () => {
      if (!cancelled) {
        setToken(storedToken);
        setAuthChecked(true);
      }
      if (storedToken && !cancelled) {
        await loadCustomers(storedToken, "", 1);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [loadCustomers]);

  function handleCustomerSearchSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = customerSearch.trim();
    setCustomerQuery(trimmed);
    setCustomerPage(1);
    if (token) {
      void loadCustomers(token, trimmed, 1);
    }
  }

  function handleDeviceSearchSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = deviceSearch.trim();
    setDeviceQuery(trimmed);
    setDevicePage(1);
    if (token) {
      void loadDevices(token, trimmed, 1);
    }
  }

  function handleTabChange(nextTab: ActiveTab) {
    setActiveTab(nextTab);
    setBanner(null);
    if (!token) return;
    if (nextTab === "customers") {
      void loadCustomers(token, customerQuery, customerPage);
    } else {
      void loadDevices(token, deviceQuery, devicePage);
    }
  }

  function openCreateCustomer() {
    setEditingCustomer(null);
    setCustomerForm(EMPTY_CUSTOMER_FORM);
    setCustomerFormError(null);
    setDuplicatePhoneWarning(false);
    setShowCustomerForm(true);
  }

  function openEditCustomer(customer: Customer) {
    setEditingCustomer(customer);
    setCustomerForm({
      full_name: customer.full_name,
      phone_primary: customer.phone_primary,
      phone_secondary: customer.phone_secondary ?? "",
      email: customer.email ?? "",
      address_line: customer.address_line ?? "",
      city: customer.city ?? "",
      allow_duplicate_phone: false,
    });
    setCustomerFormError(null);
    setDuplicatePhoneWarning(false);
    setShowCustomerForm(true);
  }

  async function handleCustomerSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;

    const fullName = customerForm.full_name.trim();
    const phonePrimary = customerForm.phone_primary.trim();
    if (!fullName || !phonePrimary) {
      setCustomerFormError("Full name and primary phone number are required.");
      return;
    }

    setCustomerSaving(true);
    setCustomerFormError(null);

    const payload: CustomerCreateInput = {
      full_name: fullName,
      phone_primary: phonePrimary,
      phone_secondary: customerForm.phone_secondary.trim() || null,
      email: customerForm.email.trim() || null,
      address_line: customerForm.address_line.trim() || null,
      city: customerForm.city.trim() || null,
      allow_duplicate_phone: customerForm.allow_duplicate_phone,
    };

    try {
      let saved: Customer;
      if (editingCustomer) {
        saved = await customerService.updateCustomer(
          token,
          editingCustomer.customer_id,
          payload,
        );
        setBanner({
          kind: "success",
          text: `Updated customer ${saved.customer_code} (${saved.full_name}).`,
        });
      } else {
        saved = await customerService.createCustomer(token, payload);
        setBanner({
          kind: "success",
          text: `Recorded new customer ${saved.customer_code} (${saved.full_name}).`,
        });
      }
      setShowCustomerForm(false);
      setDuplicatePhoneWarning(false);
      await loadCustomers(token, customerQuery, customerPage);
      await loadCustomerDetails(token, saved);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 409) {
        setDuplicatePhoneWarning(true);
      }
      setCustomerFormError(
        getErrorMessage(error, "Unable to save customer record."),
      );
    } finally {
      setCustomerSaving(false);
    }
  }

  function openCreateDevice() {
    setEditingDevice(null);
    setDeviceForm(EMPTY_DEVICE_FORM);
    setDeviceFormError(null);
    setShowDeviceForm(true);
  }

  function openEditDevice(device: Device) {
    setEditingDevice(device);
    setDeviceForm({
      device_type: device.device_type,
      brand: device.brand ?? "",
      model: device.model ?? "",
      serial_imei: device.serial_imei ?? "",
      notes: device.notes ?? "",
    });
    setDeviceFormError(null);
    setShowDeviceForm(true);
  }

  async function handleDeviceSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || !selectedCustomer) return;

    const deviceType = deviceForm.device_type.trim();
    if (!deviceType) {
      setDeviceFormError("Device type is required (e.g., Mobile Phone, DTV Decoder, 4G Router).");
      return;
    }

    setDeviceSaving(true);
    setDeviceFormError(null);

    const payload: DeviceCreateInput = {
      device_type: deviceType,
      brand: deviceForm.brand.trim() || null,
      model: deviceForm.model.trim() || null,
      serial_imei: deviceForm.serial_imei.trim() || null,
      notes: deviceForm.notes.trim() || null,
    };

    try {
      if (editingDevice) {
        await customerService.updateDevice(
          token,
          editingDevice.device_id,
          payload,
        );
        setBanner({ kind: "success", text: "Device record updated." });
      } else {
        await customerService.createDevice(
          token,
          selectedCustomer.customer_id,
          payload,
        );
        setBanner({
          kind: "success",
          text: `Device linked to ${selectedCustomer.full_name}.`,
        });
      }
      setShowDeviceForm(false);
      await loadCustomerDetails(token, selectedCustomer);
    } catch (error) {
      setDeviceFormError(getErrorMessage(error, "Unable to save device record."));
    } finally {
      setDeviceSaving(false);
    }
  }

  const totalCustomerPages = Math.max(1, Math.ceil(customersTotal / PAGE_SIZE));
  const totalDevicePages = Math.max(1, Math.ceil(devicesTotal / PAGE_SIZE));

  return (
    <DashboardShell>
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-5">
        {/* Page Header */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-xs font-medium text-[#475569]">
              Internal Staff Records · No customer self-registration
            </p>
            <h1 className="text-2xl font-bold tracking-tight text-[#0F172A]">
              Customers &amp; Devices
            </h1>
          </div>
          {token ? (
            <button
              type="button"
              onClick={openCreateCustomer}
              className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-lg bg-[#0369A1] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#075985]"
            >
              <UserPlus className="h-4 w-4" aria-hidden="true" />
              New Customer
            </button>
          ) : null}
        </div>

        {/* Status Banner */}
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

        {/* Auth Gate */}
        {authChecked && !token ? (
          <div className="flex flex-col items-start gap-3 rounded-xl border border-[#CBD5E1] bg-white p-6">
            <div className="flex items-center gap-2 text-[#0369A1]">
              <AlertCircle className="h-5 w-5" aria-hidden="true" />
              <h2 className="text-base font-semibold text-[#0F172A]">
                Staff Sign In Required
              </h2>
            </div>
            <p className="text-sm text-[#475569]">
              Customer and device records are restricted to authenticated staff
              members. Please sign in to search or record service intake data.
            </p>
            <Link
              href="/login"
              className="inline-flex min-h-10 items-center rounded-lg bg-[#0369A1] px-4 py-2 text-sm font-semibold text-white hover:bg-[#075985]"
            >
              Go to Staff Sign In
            </Link>
          </div>
        ) : null}

        {/* Tab Bar */}
        {token ? (
          <>
            <div
              role="tablist"
              aria-label="Customer and device sections"
              className="flex flex-wrap items-center gap-2 border-b border-[#CBD5E1] pb-3"
            >
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "customers"}
                onClick={() => handleTabChange("customers")}
                className={`inline-flex cursor-pointer items-center gap-2 rounded-full px-4 py-1.5 text-sm font-semibold transition-colors ${
                  activeTab === "customers"
                    ? "bg-[#0369A1] text-white"
                    : "border border-[#CBD5E1] bg-white text-[#475569] hover:bg-[#EDF4FA] hover:text-[#0F172A]"
                }`}
              >
                <Users className="h-4 w-4" aria-hidden="true" />
                Customers ({customersTotal})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "devices"}
                onClick={() => handleTabChange("devices")}
                className={`inline-flex cursor-pointer items-center gap-2 rounded-full px-4 py-1.5 text-sm font-semibold transition-colors ${
                  activeTab === "devices"
                    ? "bg-[#0369A1] text-white"
                    : "border border-[#CBD5E1] bg-white text-[#475569] hover:bg-[#EDF4FA] hover:text-[#0F172A]"
                }`}
              >
                <Smartphone className="h-4 w-4" aria-hidden="true" />
                Device Lookup ({devicesTotal})
              </button>
            </div>

            {/* CUSTOMERS TAB */}
            {activeTab === "customers" ? (
              <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
                {/* Left: Search + Table */}
                <div className="flex flex-col gap-4 lg:col-span-7">
                  <form
                    onSubmit={handleCustomerSearchSubmit}
                    className="flex flex-wrap items-center gap-2 rounded-xl border border-[#CBD5E1] bg-white p-3"
                  >
                    <div className="relative min-w-52 flex-1">
                      <Search
                        className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]"
                        aria-hidden="true"
                      />
                      <input
                        type="search"
                        value={customerSearch}
                        onChange={(e) => setCustomerSearch(e.target.value)}
                        aria-label="Search customers by name, code, or phone"
                        placeholder="Search by name, customer code, or phone..."
                        className="min-h-10 w-full rounded-lg border border-[#CBD5E1] bg-white pl-9 pr-3 text-sm text-[#0F172A] placeholder:text-[#64748B] focus:border-[#0369A1] focus:outline-none focus:ring-1 focus:ring-[#0369A1]"
                      />
                    </div>
                    <button
                      type="submit"
                      className="min-h-10 cursor-pointer rounded-lg bg-[#0369A1] px-4 py-2 text-sm font-semibold text-white hover:bg-[#075985]"
                    >
                      Search
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        void loadCustomers(token, customerQuery, customerPage)
                      }
                      aria-label="Refresh customers list"
                      className="inline-flex min-h-10 cursor-pointer items-center justify-center rounded-lg border border-[#CBD5E1] bg-white px-3 text-[#0F172A] hover:bg-[#EDF4FA]"
                    >
                      <RefreshCw className="h-4 w-4" aria-hidden="true" />
                    </button>
                  </form>

                  {customersError ? (
                    <div
                      role="alert"
                      className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEE2E2] p-3 text-sm text-[#7F1D1D]"
                    >
                      <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                      {customersError}
                    </div>
                  ) : null}

                  <div className="overflow-hidden rounded-xl border border-[#CBD5E1] bg-white">
                    <div className="overflow-x-auto">
                      <table className="w-full border-collapse text-left text-sm">
                        <thead className="border-b border-[#CBD5E1] bg-[#F1F5F9] text-xs font-semibold uppercase tracking-wide text-[#475569]">
                          <tr>
                            <th className="px-4 py-3">Customer</th>
                            <th className="px-4 py-3">Phone</th>
                            <th className="px-4 py-3">City</th>
                            <th className="px-4 py-3 text-right">Action</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E2E8F0]">
                          {customersLoading ? (
                            <tr>
                              <td
                                colSpan={4}
                                className="px-4 py-8 text-center text-[#475569]"
                              >
                                <span className="inline-flex items-center gap-2">
                                  <Loader2
                                    className="h-4 w-4 animate-spin text-[#0369A1]"
                                    aria-hidden="true"
                                  />
                                  Loading customers...
                                </span>
                              </td>
                            </tr>
                          ) : customers.length > 0 ? (
                            customers.map((customer) => {
                              const isSelected =
                                selectedCustomer?.customer_id ===
                                customer.customer_id;
                              return (
                                <tr
                                  key={customer.customer_id}
                                  className={
                                    isSelected
                                      ? "bg-[#E0F2FE]/60"
                                      : "hover:bg-[#F8FAFC]"
                                  }
                                >
                                  <td className="px-4 py-3">
                                    <p className="font-semibold text-[#0F172A]">
                                      {customer.full_name}
                                    </p>
                                    <p className="font-mono text-xs text-[#0369A1]">
                                      {customer.customer_code}
                                    </p>
                                  </td>
                                  <td className="px-4 py-3 font-mono text-xs text-[#334155]">
                                    {customer.phone_primary}
                                  </td>
                                  <td className="px-4 py-3 text-[#475569]">
                                    {customer.city || "—"}
                                  </td>
                                  <td className="px-4 py-3 text-right">
                                    <button
                                      type="button"
                                      onClick={() =>
                                        void loadCustomerDetails(token, customer)
                                      }
                                      className="cursor-pointer rounded-md border border-[#CBD5E1] bg-white px-3 py-1 text-xs font-semibold text-[#0369A1] hover:bg-[#E0F2FE]"
                                    >
                                      View
                                    </button>
                                  </td>
                                </tr>
                              );
                            })
                          ) : (
                            <tr>
                              <td
                                colSpan={4}
                                className="px-4 py-8 text-center text-[#475569]"
                              >
                                {customerQuery
                                  ? `No customers matched "${customerQuery}".`
                                  : "No customers recorded yet. Click New Customer to create one."}
                              </td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>

                    {/* Pagination */}
                    <div className="flex items-center justify-between border-t border-[#E2E8F0] px-4 py-2.5 text-xs text-[#475569]">
                      <span>
                        Page {customerPage} of {totalCustomerPages} ({customersTotal}{" "}
                        records)
                      </span>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          disabled={customerPage <= 1 || customersLoading}
                          onClick={() => {
                            const prev = customerPage - 1;
                            setCustomerPage(prev);
                            void loadCustomers(token, customerQuery, prev);
                          }}
                          className="cursor-pointer rounded border border-[#CBD5E1] px-2.5 py-1 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          Previous
                        </button>
                        <button
                          type="button"
                          disabled={
                            customerPage >= totalCustomerPages || customersLoading
                          }
                          onClick={() => {
                            const next = customerPage + 1;
                            setCustomerPage(next);
                            void loadCustomers(token, customerQuery, next);
                          }}
                          className="cursor-pointer rounded border border-[#CBD5E1] px-2.5 py-1 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          Next
                        </button>
                      </div>
                    </div>
                  </div>
                </div>

                {/* Right: Customer Detail + Devices + History */}
                <div className="lg:col-span-5">
                  {selectedCustomer ? (
                    <div className="flex flex-col gap-4 rounded-xl border border-[#CBD5E1] bg-white p-5">
                      <div className="flex items-start justify-between gap-2 border-b border-[#E2E8F0] pb-3">
                        <div>
                          <p className="font-mono text-xs font-medium text-[#0369A1]">
                            {selectedCustomer.customer_code}
                          </p>
                          <h2 className="text-lg font-bold text-[#0F172A]">
                            {selectedCustomer.full_name}
                          </h2>
                          <p className="text-xs text-[#475569]">
                            Recorded {formatDate(selectedCustomer.created_at)}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => openEditCustomer(selectedCustomer)}
                          className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#0F172A] hover:bg-[#EDF4FA]"
                        >
                          <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                          Edit
                        </button>
                      </div>

                      <dl className="grid grid-cols-2 gap-3 text-xs">
                        <div>
                          <dt className="text-[#64748B]">Primary Phone</dt>
                          <dd className="font-mono font-medium text-[#0F172A]">
                            {selectedCustomer.phone_primary}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-[#64748B]">Secondary Phone</dt>
                          <dd className="font-mono font-medium text-[#0F172A]">
                            {selectedCustomer.phone_secondary || "—"}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-[#64748B]">Email</dt>
                          <dd className="truncate font-medium text-[#0F172A]">
                            {selectedCustomer.email || "—"}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-[#64748B]">City</dt>
                          <dd className="font-medium text-[#0F172A]">
                            {selectedCustomer.city || "—"}
                          </dd>
                        </div>
                        <div className="col-span-2">
                          <dt className="text-[#64748B]">Address</dt>
                          <dd className="font-medium text-[#0F172A]">
                            {selectedCustomer.address_line || "—"}
                          </dd>
                        </div>
                      </dl>

                      {detailError ? (
                        <div
                          role="alert"
                          className="rounded-lg border border-[#FECACA] bg-[#FEE2E2] p-2.5 text-xs text-[#7F1D1D]"
                        >
                          {detailError}
                        </div>
                      ) : null}

                      {/* Linked Devices */}
                      <div className="border-t border-[#E2E8F0] pt-3">
                        <div className="mb-2 flex items-center justify-between">
                          <h3 className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#0F172A]">
                            <Smartphone
                              className="h-4 w-4 text-[#0369A1]"
                              aria-hidden="true"
                            />
                            Devices ({customerDevices.length})
                          </h3>
                          <button
                            type="button"
                            onClick={openCreateDevice}
                            className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-[#E0F2FE] px-2.5 py-1 text-xs font-semibold text-[#075985] hover:bg-[#BAE6FD]"
                          >
                            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                            Add Device
                          </button>
                        </div>

                        {detailLoading ? (
                          <p className="py-2 text-xs text-[#64748B]">
                            Loading linked devices...
                          </p>
                        ) : customerDevices.length > 0 ? (
                          <ul className="flex flex-col gap-2">
                            {customerDevices.map((device) => (
                              <li
                                key={device.device_id}
                                className="flex items-start justify-between gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs"
                              >
                                <div className="min-w-0">
                                  <p className="font-semibold text-[#0F172A]">
                                    {[device.device_type, device.brand, device.model]
                                      .filter(Boolean)
                                      .join(" · ")}
                                  </p>
                                  <p className="font-mono text-[#475569]">
                                    IMEI / Serial: {device.serial_imei || "—"}
                                  </p>
                                </div>
                                <button
                                  type="button"
                                  onClick={() => openEditDevice(device)}
                                  className="cursor-pointer rounded border border-[#CBD5E1] bg-white px-2 py-0.5 text-xs text-[#0369A1] hover:bg-[#E0F2FE]"
                                >
                                  Edit
                                </button>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="rounded-lg border border-dashed border-[#CBD5E1] p-3 text-xs text-[#64748B]">
                            No device recorded (optional for non-device service
                            requests).
                          </p>
                        )}
                      </div>

                      {/* Add / Edit Device Inline Form */}
                      {showDeviceForm ? (
                        <form
                          onSubmit={(e) => void handleDeviceSubmit(e)}
                          className="flex flex-col gap-2.5 rounded-lg border border-[#0369A1]/30 bg-[#F0F9FF] p-3 text-xs"
                        >
                          <div className="flex items-center justify-between">
                            <h4 className="font-semibold text-[#0F172A]">
                              {editingDevice ? "Edit Device" : "Record Device"}
                            </h4>
                            <button
                              type="button"
                              onClick={() => setShowDeviceForm(false)}
                              aria-label="Close device form"
                              className="cursor-pointer rounded p-0.5 text-[#475569] hover:bg-black/5"
                            >
                              <X className="h-4 w-4" aria-hidden="true" />
                            </button>
                          </div>
                          {deviceFormError ? (
                            <p role="alert" className="text-[#991B1B]">
                              {deviceFormError}
                            </p>
                          ) : null}
                          <input
                            type="text"
                            required
                            placeholder="Device type (e.g., Mobile Phone, DTV Decoder) *"
                            value={deviceForm.device_type}
                            onChange={(e) =>
                              setDeviceForm((prev) => ({
                                ...prev,
                                device_type: e.target.value,
                              }))
                            }
                            className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-[#0F172A]"
                          />
                          <div className="grid grid-cols-2 gap-2">
                            <input
                              type="text"
                              placeholder="Brand"
                              value={deviceForm.brand}
                              onChange={(e) =>
                                setDeviceForm((prev) => ({
                                  ...prev,
                                  brand: e.target.value,
                                }))
                              }
                              className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-[#0F172A]"
                            />
                            <input
                              type="text"
                              placeholder="Model"
                              value={deviceForm.model}
                              onChange={(e) =>
                                setDeviceForm((prev) => ({
                                  ...prev,
                                  model: e.target.value,
                                }))
                              }
                              className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-[#0F172A]"
                            />
                          </div>
                          <input
                            type="text"
                            placeholder="Serial number / IMEI (optional)"
                            value={deviceForm.serial_imei}
                            onChange={(e) =>
                              setDeviceForm((prev) => ({
                                ...prev,
                                serial_imei: e.target.value,
                              }))
                            }
                            className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1.5 font-mono text-[#0F172A]"
                          />
                          <textarea
                            rows={2}
                            placeholder="Notes (optional)"
                            value={deviceForm.notes}
                            onChange={(e) =>
                              setDeviceForm((prev) => ({
                                ...prev,
                                notes: e.target.value,
                              }))
                            }
                            className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-[#0F172A]"
                          />
                          <div className="flex justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => setShowDeviceForm(false)}
                              className="cursor-pointer rounded border border-[#CBD5E1] bg-white px-3 py-1 font-medium text-[#475569]"
                            >
                              Cancel
                            </button>
                            <button
                              type="submit"
                              disabled={deviceSaving}
                              className="inline-flex cursor-pointer items-center gap-1 rounded bg-[#0369A1] px-3 py-1 font-semibold text-white hover:bg-[#075985] disabled:opacity-60"
                            >
                              {deviceSaving ? "Saving..." : "Save Device"}
                            </button>
                          </div>
                        </form>
                      ) : null}

                      {/* Linked Service History */}
                      <div className="border-t border-[#E2E8F0] pt-3">
                        <h3 className="mb-2 inline-flex items-center gap-1.5 text-sm font-semibold text-[#0F172A]">
                          <History
                            className="h-4 w-4 text-[#0369A1]"
                            aria-hidden="true"
                          />
                          Service History ({customerHistory.length})
                        </h3>
                        {detailLoading ? (
                          <p className="py-2 text-xs text-[#64748B]">
                            Loading service history...
                          </p>
                        ) : customerHistory.length > 0 ? (
                          <ul className="flex flex-col gap-2">
                            {customerHistory.map((entry) => (
                              <li
                                key={entry.request.request_id}
                                className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs"
                              >
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-mono font-semibold text-[#0369A1]">
                                    {entry.request.request_number}
                                  </span>
                                  <span className="rounded-full bg-[#E0F2FE] px-2 py-0.5 font-medium text-[#075985]">
                                    {formatLabel(entry.request.request_status)}
                                  </span>
                                </div>
                                <p className="mt-1 text-[#0F172A]">
                                  {entry.request.reported_issue}
                                </p>
                                <p className="mt-0.5 text-[#64748B]">
                                  {formatLabel(entry.request.service_category)} ·{" "}
                                  {formatDate(entry.request.requested_at)}
                                </p>
                                {entry.jobs.length > 0 ? (
                                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                                    {entry.jobs.map((job) => (
                                      <span
                                        key={job.job_id}
                                        className="rounded border border-[#CBD5E1] bg-white px-2 py-0.5 font-mono text-[11px] text-[#334155]"
                                      >
                                        {job.job_number}:{" "}
                                        {formatLabel(job.current_status)}
                                      </span>
                                    ))}
                                  </div>
                                ) : null}
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="rounded-lg border border-dashed border-[#CBD5E1] p-3 text-xs text-[#64748B]">
                            No past service requests or job cards linked yet.
                          </p>
                        )}
                      </div>
                    </div>
                  ) : (
                    <div className="flex h-full min-h-56 flex-col items-center justify-center rounded-xl border border-dashed border-[#CBD5E1] bg-white p-6 text-center">
                      <Users
                        className="mb-2 h-8 w-8 text-[#94A3B8]"
                        aria-hidden="true"
                      />
                      <p className="text-sm font-semibold text-[#0F172A]">
                        Select a customer
                      </p>
                      <p className="mt-1 text-xs text-[#64748B]">
                        Choose a customer from the table to inspect contact
                        details, linked devices, and service history.
                      </p>
                    </div>
                  )}
                </div>
              </div>
            ) : (
              /* DEVICES TAB */
              <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
                <div className="flex flex-col gap-4 lg:col-span-7">
                  <form
                    onSubmit={handleDeviceSearchSubmit}
                    className="flex flex-wrap items-center gap-2 rounded-xl border border-[#CBD5E1] bg-white p-3"
                  >
                    <div className="relative min-w-52 flex-1">
                      <Search
                        className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]"
                        aria-hidden="true"
                      />
                      <input
                        type="search"
                        value={deviceSearch}
                        onChange={(e) => setDeviceSearch(e.target.value)}
                        aria-label="Search devices by type, brand, model, or serial/IMEI"
                        placeholder="Search by type, brand, model, or serial/IMEI..."
                        className="min-h-10 w-full rounded-lg border border-[#CBD5E1] bg-white pl-9 pr-3 text-sm text-[#0F172A] placeholder:text-[#64748B] focus:border-[#0369A1] focus:outline-none focus:ring-1 focus:ring-[#0369A1]"
                      />
                    </div>
                    <button
                      type="submit"
                      className="min-h-10 cursor-pointer rounded-lg bg-[#0369A1] px-4 py-2 text-sm font-semibold text-white hover:bg-[#075985]"
                    >
                      Lookup
                    </button>
                  </form>

                  {devicesError ? (
                    <div
                      role="alert"
                      className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEE2E2] p-3 text-sm text-[#7F1D1D]"
                    >
                      <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                      {devicesError}
                    </div>
                  ) : null}

                  <div className="overflow-hidden rounded-xl border border-[#CBD5E1] bg-white">
                    <div className="overflow-x-auto">
                      <table className="w-full border-collapse text-left text-sm">
                        <thead className="border-b border-[#CBD5E1] bg-[#F1F5F9] text-xs font-semibold uppercase tracking-wide text-[#475569]">
                          <tr>
                            <th className="px-4 py-3">Device</th>
                            <th className="px-4 py-3">Serial / IMEI</th>
                            <th className="px-4 py-3">Recorded</th>
                            <th className="px-4 py-3 text-right">Action</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E2E8F0]">
                          {devicesLoading ? (
                            <tr>
                              <td
                                colSpan={4}
                                className="px-4 py-8 text-center text-[#475569]"
                              >
                                Loading devices...
                              </td>
                            </tr>
                          ) : devices.length > 0 ? (
                            devices.map((device) => (
                              <tr
                                key={device.device_id}
                                className={
                                  selectedDevice?.device_id === device.device_id
                                    ? "bg-[#E0F2FE]/60"
                                    : "hover:bg-[#F8FAFC]"
                                }
                              >
                                <td className="px-4 py-3">
                                  <p className="font-semibold text-[#0F172A]">
                                    {device.device_type}
                                  </p>
                                  <p className="text-xs text-[#475569]">
                                    {[device.brand, device.model]
                                      .filter(Boolean)
                                      .join(" ") || "—"}
                                  </p>
                                </td>
                                <td className="px-4 py-3 font-mono text-xs text-[#334155]">
                                  {device.serial_imei || "—"}
                                </td>
                                <td className="px-4 py-3 text-xs text-[#475569]">
                                  {formatDate(device.created_at)}
                                </td>
                                <td className="px-4 py-3 text-right">
                                  <button
                                    type="button"
                                    onClick={() =>
                                      void loadDeviceDetails(token, device)
                                    }
                                    className="cursor-pointer rounded-md border border-[#CBD5E1] bg-white px-3 py-1 text-xs font-semibold text-[#0369A1] hover:bg-[#E0F2FE]"
                                  >
                                    History
                                  </button>
                                </td>
                              </tr>
                            ))
                          ) : (
                            <tr>
                              <td
                                colSpan={4}
                                className="px-4 py-8 text-center text-[#475569]"
                              >
                                {deviceQuery
                                  ? `No devices matched "${deviceQuery}".`
                                  : "No devices recorded yet."}
                              </td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>

                    <div className="flex items-center justify-between border-t border-[#E2E8F0] px-4 py-2.5 text-xs text-[#475569]">
                      <span>
                        Page {devicePage} of {totalDevicePages} ({devicesTotal}{" "}
                        records)
                      </span>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          disabled={devicePage <= 1 || devicesLoading}
                          onClick={() => {
                            const prev = devicePage - 1;
                            setDevicePage(prev);
                            void loadDevices(token, deviceQuery, prev);
                          }}
                          className="cursor-pointer rounded border border-[#CBD5E1] px-2.5 py-1 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          Previous
                        </button>
                        <button
                          type="button"
                          disabled={
                            devicePage >= totalDevicePages || devicesLoading
                          }
                          onClick={() => {
                            const next = devicePage + 1;
                            setDevicePage(next);
                            void loadDevices(token, deviceQuery, next);
                          }}
                          className="cursor-pointer rounded border border-[#CBD5E1] px-2.5 py-1 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          Next
                        </button>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="lg:col-span-5">
                  {selectedDevice ? (
                    <div className="flex flex-col gap-3 rounded-xl border border-[#CBD5E1] bg-white p-5">
                      <div>
                        <p className="text-xs font-medium text-[#0369A1]">
                          {selectedDevice.device_type}
                        </p>
                        <h2 className="text-lg font-bold text-[#0F172A]">
                          {[selectedDevice.brand, selectedDevice.model]
                            .filter(Boolean)
                            .join(" ") || "Unnamed Model"}
                        </h2>
                        <p className="font-mono text-xs text-[#475569]">
                          Serial / IMEI: {selectedDevice.serial_imei || "—"}
                        </p>
                      </div>
                      {selectedDevice.notes ? (
                        <p className="rounded-lg bg-[#F8FAFC] p-2.5 text-xs text-[#334155]">
                          {selectedDevice.notes}
                        </p>
                      ) : null}

                      <div className="border-t border-[#E2E8F0] pt-3">
                        <h3 className="mb-2 inline-flex items-center gap-1.5 text-sm font-semibold text-[#0F172A]">
                          <History
                            className="h-4 w-4 text-[#0369A1]"
                            aria-hidden="true"
                          />
                          Device Service History
                        </h3>
                        {deviceHistoryLoading ? (
                          <p className="text-xs text-[#64748B]">
                            Loading device history...
                          </p>
                        ) : deviceHistoryError ? (
                          <p className="text-xs text-[#991B1B]">
                            {deviceHistoryError}
                          </p>
                        ) : deviceHistory.length > 0 ? (
                          <ul className="flex flex-col gap-2">
                            {deviceHistory.map((entry) => (
                              <li
                                key={entry.request.request_id}
                                className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs"
                              >
                                <div className="flex items-center justify-between">
                                  <span className="font-mono font-semibold text-[#0369A1]">
                                    {entry.request.request_number}
                                  </span>
                                  <span className="rounded-full bg-[#E0F2FE] px-2 py-0.5 text-[#075985]">
                                    {formatLabel(entry.request.request_status)}
                                  </span>
                                </div>
                                <p className="mt-1 text-[#0F172A]">
                                  {entry.request.reported_issue}
                                </p>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="rounded-lg border border-dashed border-[#CBD5E1] p-3 text-xs text-[#64748B]">
                            No service requests recorded for this device yet.
                          </p>
                        )}
                      </div>
                    </div>
                  ) : (
                    <div className="flex h-full min-h-56 flex-col items-center justify-center rounded-xl border border-dashed border-[#CBD5E1] bg-white p-6 text-center">
                      <Smartphone
                        className="mb-2 h-8 w-8 text-[#94A3B8]"
                        aria-hidden="true"
                      />
                      <p className="text-sm font-semibold text-[#0F172A]">
                        Select a device
                      </p>
                      <p className="mt-1 text-xs text-[#64748B]">
                        Lookup any device by IMEI, serial number, brand, or
                        model to inspect its service history.
                      </p>
                    </div>
                  )}
                </div>
              </div>
            )}
          </>
        ) : null}

        {/* CREATE / EDIT CUSTOMER MODAL */}
        {showCustomerForm ? (
          <div
            role="dialog"
            aria-modal="true"
            aria-label={editingCustomer ? "Edit customer" : "Create customer"}
            className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
          >
            <form
              onSubmit={(e) => void handleCustomerSubmit(e)}
              className="flex w-full max-w-lg flex-col gap-3 rounded-xl border border-[#CBD5E1] bg-white p-6 shadow-xl"
            >
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
                <h2 className="text-lg font-bold text-[#0F172A]">
                  {editingCustomer
                    ? `Edit ${editingCustomer.customer_code}`
                    : "Record New Customer"}
                </h2>
                <button
                  type="button"
                  onClick={() => setShowCustomerForm(false)}
                  aria-label="Close customer form"
                  className="cursor-pointer rounded p-1 text-[#475569] hover:bg-[#F1F5F9]"
                >
                  <X className="h-5 w-5" aria-hidden="true" />
                </button>
              </div>

              {customerFormError ? (
                <div
                  role="alert"
                  className="rounded-lg border border-[#FECACA] bg-[#FEE2E2] p-3 text-xs text-[#7F1D1D]"
                >
                  {customerFormError}
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-xs font-medium text-[#334155] sm:col-span-2">
                  Full Name *
                  <input
                    type="text"
                    required
                    value={customerForm.full_name}
                    onChange={(e) =>
                      setCustomerForm((prev) => ({
                        ...prev,
                        full_name: e.target.value,
                      }))
                    }
                    className="min-h-10 rounded-lg border border-[#CBD5E1] px-3 text-sm text-[#0F172A] focus:border-[#0369A1] focus:outline-none"
                  />
                </label>

                <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                  Primary Phone *
                  <input
                    type="tel"
                    required
                    placeholder="0771234567"
                    value={customerForm.phone_primary}
                    onChange={(e) =>
                      setCustomerForm((prev) => ({
                        ...prev,
                        phone_primary: e.target.value,
                      }))
                    }
                    className="min-h-10 rounded-lg border border-[#CBD5E1] px-3 font-mono text-sm text-[#0F172A] focus:border-[#0369A1] focus:outline-none"
                  />
                </label>

                <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                  Secondary Phone
                  <input
                    type="tel"
                    value={customerForm.phone_secondary}
                    onChange={(e) =>
                      setCustomerForm((prev) => ({
                        ...prev,
                        phone_secondary: e.target.value,
                      }))
                    }
                    className="min-h-10 rounded-lg border border-[#CBD5E1] px-3 font-mono text-sm text-[#0F172A] focus:border-[#0369A1] focus:outline-none"
                  />
                </label>

                <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                  Email
                  <input
                    type="email"
                    value={customerForm.email}
                    onChange={(e) =>
                      setCustomerForm((prev) => ({
                        ...prev,
                        email: e.target.value,
                      }))
                    }
                    className="min-h-10 rounded-lg border border-[#CBD5E1] px-3 text-sm text-[#0F172A] focus:border-[#0369A1] focus:outline-none"
                  />
                </label>

                <label className="flex flex-col gap-1 text-xs font-medium text-[#334155]">
                  City
                  <input
                    type="text"
                    value={customerForm.city}
                    onChange={(e) =>
                      setCustomerForm((prev) => ({
                        ...prev,
                        city: e.target.value,
                      }))
                    }
                    className="min-h-10 rounded-lg border border-[#CBD5E1] px-3 text-sm text-[#0F172A] focus:border-[#0369A1] focus:outline-none"
                  />
                </label>

                <label className="flex flex-col gap-1 text-xs font-medium text-[#334155] sm:col-span-2">
                  Address
                  <input
                    type="text"
                    value={customerForm.address_line}
                    onChange={(e) =>
                      setCustomerForm((prev) => ({
                        ...prev,
                        address_line: e.target.value,
                      }))
                    }
                    className="min-h-10 rounded-lg border border-[#CBD5E1] px-3 text-sm text-[#0F172A] focus:border-[#0369A1] focus:outline-none"
                  />
                </label>
              </div>

              {duplicatePhoneWarning ? (
                <label className="flex items-start gap-2 rounded-lg border border-[#FCD34D] bg-[#FEF3C7] p-3 text-xs text-[#92400E]">
                  <input
                    type="checkbox"
                    checked={customerForm.allow_duplicate_phone}
                    onChange={(e) =>
                      setCustomerForm((prev) => ({
                        ...prev,
                        allow_duplicate_phone: e.target.checked,
                      }))
                    }
                    className="mt-0.5"
                  />
                  <span>
                    Confirm this is a distinct customer sharing the same phone
                    number (`allow_duplicate_phone`).
                  </span>
                </label>
              ) : null}

              <div className="mt-2 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowCustomerForm(false)}
                  className="min-h-10 cursor-pointer rounded-lg border border-[#CBD5E1] bg-white px-4 py-2 text-sm font-medium text-[#475569] hover:bg-[#F8FAFC]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={customerSaving}
                  className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-lg bg-[#0369A1] px-4 py-2 text-sm font-semibold text-white hover:bg-[#075985] disabled:opacity-60"
                >
                  {customerSaving ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                      Saving...
                    </>
                  ) : editingCustomer ? (
                    "Update Customer"
                  ) : (
                    "Save Customer"
                  )}
                </button>
              </div>
            </form>
          </div>
        ) : null}
      </div>
    </DashboardShell>
  );
}
