import { apiClient } from "@/services/api-client";
import type { PaginatedResponse } from "@/types/api";
import type {
  Customer,
  CustomerCreateInput,
  CustomerUpdateInput,
  Device,
  DeviceCreateInput,
  DeviceUpdateInput,
  ServiceHistoryEntry,
} from "@/types/customer";

export interface ListQueryParams {
  search?: string;
  page?: number;
  page_size?: number;
}

export interface CustomerListParams extends ListQueryParams {
  phone?: string;
}

export interface DeviceListParams extends ListQueryParams {
  serial_imei?: string;
}

function buildQuery(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && String(value).trim() !== "") {
      search.set(key, String(value).trim());
    }
  });
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

function authHeaders(accessToken: string): HeadersInit {
  return { Authorization: `Bearer ${accessToken}` };
}

/**
 * Staff-only customer, device, and service history API client
 * aligned with M4-01, M4-02, and M4-08 backend endpoints.
 */
export const customerService = {
  listCustomers(accessToken: string, params: CustomerListParams = {}) {
    const query = buildQuery({
      search: params.search,
      phone: params.phone,
      page: params.page ?? 1,
      page_size: params.page_size ?? 20,
    });
    return apiClient.get<PaginatedResponse<Customer>>(`/customers${query}`, {
      cache: "no-store",
      headers: authHeaders(accessToken),
    });
  },

  getCustomer(accessToken: string, customerId: string) {
    return apiClient.get<Customer>(`/customers/${customerId}`, {
      cache: "no-store",
      headers: authHeaders(accessToken),
    });
  },

  createCustomer(accessToken: string, payload: CustomerCreateInput) {
    return apiClient.post<Customer>("/customers", payload, {
      headers: authHeaders(accessToken),
    });
  },

  updateCustomer(
    accessToken: string,
    customerId: string,
    payload: CustomerUpdateInput,
  ) {
    return apiClient.patch<Customer>(`/customers/${customerId}`, payload, {
      headers: authHeaders(accessToken),
    });
  },

  getCustomerServiceHistory(
    accessToken: string,
    customerId: string,
    params: { page?: number; page_size?: number } = {},
  ) {
    const query = buildQuery({
      page: params.page ?? 1,
      page_size: params.page_size ?? 20,
    });
    return apiClient.get<PaginatedResponse<ServiceHistoryEntry>>(
      `/customers/${customerId}/service-history${query}`,
      {
        cache: "no-store",
        headers: authHeaders(accessToken),
      },
    );
  },

  listCustomerDevices(
    accessToken: string,
    customerId: string,
    params: { page?: number; page_size?: number } = {},
  ) {
    const query = buildQuery({
      page: params.page ?? 1,
      page_size: params.page_size ?? 20,
    });
    return apiClient.get<PaginatedResponse<Device>>(
      `/customers/${customerId}/devices${query}`,
      {
        cache: "no-store",
        headers: authHeaders(accessToken),
      },
    );
  },

  createDevice(
    accessToken: string,
    customerId: string,
    payload: DeviceCreateInput,
  ) {
    return apiClient.post<Device>(`/customers/${customerId}/devices`, payload, {
      headers: authHeaders(accessToken),
    });
  },

  listDevices(accessToken: string, params: DeviceListParams = {}) {
    const query = buildQuery({
      search: params.search,
      serial_imei: params.serial_imei,
      page: params.page ?? 1,
      page_size: params.page_size ?? 20,
    });
    return apiClient.get<PaginatedResponse<Device>>(`/devices${query}`, {
      cache: "no-store",
      headers: authHeaders(accessToken),
    });
  },

  getDevice(accessToken: string, deviceId: string) {
    return apiClient.get<Device>(`/devices/${deviceId}`, {
      cache: "no-store",
      headers: authHeaders(accessToken),
    });
  },

  updateDevice(
    accessToken: string,
    deviceId: string,
    payload: DeviceUpdateInput,
  ) {
    return apiClient.patch<Device>(`/devices/${deviceId}`, payload, {
      headers: authHeaders(accessToken),
    });
  },

  getDeviceServiceHistory(
    accessToken: string,
    deviceId: string,
    params: { page?: number; page_size?: number } = {},
  ) {
    const query = buildQuery({
      page: params.page ?? 1,
      page_size: params.page_size ?? 20,
    });
    return apiClient.get<PaginatedResponse<ServiceHistoryEntry>>(
      `/devices/${deviceId}/service-history${query}`,
      {
        cache: "no-store",
        headers: authHeaders(accessToken),
      },
    );
  },
};
