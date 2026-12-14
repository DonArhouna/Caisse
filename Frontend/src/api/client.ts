import { useAuthStore } from "@/stores/auth";

import type {
  Category,
  CategoryInput,
  Company,
  Customer,
  CustomerAging,
  CustomerInput,
  CustomerInvoiceRow,
  CustomerPaymentInput,
  CustomerPaymentResult,
  CustomerPaymentRow,
  CustomerStatement,
  Currency,
  ImportReport,
  LoginHistoryEntry,
  LoginResponse,
  ManagedUser,
  MeResponse,
  Page,
  Permission,
  PermissionMatrix,
  Product,
  ProductInput,
  Role,
  AgingSummary,
  PurchaseOrder,
  PurchaseOrderInput,
  PurchaseReceipt,
  SheetFormat,
  StockAdjustmentInput,
  StockAdjustmentResult,
  StockAlerts,
  StockLevel,
  StockMovement,
  SupplierAging,
  SupplierDetail,
  SupplierInput,
  SupplierInvoice,
  SupplierListRow,
  SupplierPaymentRow,
  SupplierProductLink,
  SupplierStatement,
  TokenPair,
  Warehouse,
} from "./types";

const BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000/api/v1";
const API_ORIGIN = (() => {
  try {
    return new URL(BASE).origin;
  } catch {
    return "";
  }
})();

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  auth?: boolean;
  retry?: boolean;
  formData?: FormData;
}

async function parseError(res: Response): Promise<ApiError> {
  const body = await res.json().catch(() => null);
  const detail = body && typeof body.detail === "string" ? body.detail : res.statusText;
  return new ApiError(res.status, detail);
}

let refreshPromise: Promise<boolean> | null = null;

/**
 * Renouvelle l'access token à partir du cookie HttpOnly.
 * Le refresh token n'est jamais lu par le JavaScript : `credentials: "include"`.
 */
async function refreshSession(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      const res = await fetch(`${BASE}/auth/refresh`, {
        method: "POST",
        credentials: "include",
      }).catch(() => null);
      if (!res || !res.ok) return false;
      const tokens = (await res.json()) as TokenPair;
      useAuthStore.getState().setAccessToken(tokens.access_token);
      return true;
    })().finally(() => {
      refreshPromise = null;
    });
  }
  return refreshPromise;
}

/** Au démarrage : tente de restaurer la session via le cookie, puis charge le profil. */
export async function bootstrapSession(): Promise<void> {
  const store = useAuthStore.getState();
  const refreshed = await refreshSession();
  if (!refreshed) {
    store.clear();
    return;
  }
  try {
    const me = await api.auth.me();
    store.setMe(me);
  } catch {
    store.clear();
  }
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, auth = true, retry = true, formData } = options;
  const token = useAuthStore.getState().accessToken;
  const headers: Record<string, string> = {};
  if (!formData) headers["Content-Type"] = "application/json";
  if (auth && token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    credentials: "include",
    body: formData ?? (body === undefined ? undefined : JSON.stringify(body)),
  });

  if (res.status === 401 && auth && retry) {
    const refreshed = await refreshSession();
    if (refreshed) return request<T>(path, { ...options, retry: false });
    useAuthStore.getState().clear();
  }
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

type QueryParams = Record<string, string | number | boolean | undefined | null>;

function query(params: QueryParams | object): string {
  const search = new URLSearchParams();
  Object.entries(params as QueryParams).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  });
  const suffix = search.toString();
  return suffix ? `?${suffix}` : "";
}

/** Les URLs d'images renvoyées par l'API sont relatives à l'origine de l'API. */
export function apiUrl(path: string | null): string | null {
  if (!path) return null;
  if (/^https?:\/\//.test(path)) return path;
  return `${API_ORIGIN}${path}`;
}

async function download(path: string, filename: string): Promise<void> {
  const token = useAuthStore.getState().accessToken;
  const res = await fetch(`${BASE}${path}`, {
    credentials: "include",
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!res.ok) throw await parseError(res);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

async function fetchBlob(path: string, body?: unknown): Promise<Blob> {
  const token = useAuthStore.getState().accessToken;
  const res = await fetch(`${BASE}${path}`, {
    method: body === undefined ? "GET" : "POST",
    credentials: "include",
    headers: {
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw await parseError(res);
  return res.blob();
}

function openBlob(blob: Blob) {
  const url = URL.createObjectURL(blob);
  window.open(url, "_blank", "noopener,noreferrer");
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export interface ProductQuery {
  page?: number;
  page_size?: number;
  search?: string;
  category_id?: number | null;
  is_active?: boolean;
  low_stock?: boolean;
  sort?: string;
  order?: string;
}

export interface StockLevelQuery {
  warehouse_id?: number | null;
  search?: string;
  low_stock?: boolean;
  page?: number;
  page_size?: number;
  sort?: string;
  order?: string;
}

export interface StockMovementQuery {
  product_id?: number | null;
  warehouse_id?: number | null;
  movement_type?: string;
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
}

export interface SupplierQuery {
  page?: number;
  page_size?: number;
  search?: string;
  is_active?: boolean;
  sort?: string;
  order?: string;
}

export interface CustomerQuery {
  page?: number;
  page_size?: number;
  search?: string;
  is_active?: boolean;
  type?: string;
  sort?: string;
  order?: string;
}

export const api = {
  auth: {
    login: (email: string, password: string) =>
      request<LoginResponse>("/auth/login", { method: "POST", body: { email, password }, auth: false }),
    me: () => request<MeResponse>("/auth/me"),
    logout: () => request<{ message: string }>("/auth/logout", { method: "POST" }),
    switchContext: (company_id: number, site_id: number | null) =>
      request<TokenPair>("/auth/context", { method: "POST", body: { company_id, site_id } }),
    changePassword: (current_password: string, new_password: string) =>
      request<{ message: string }>("/auth/change-password", {
        method: "POST",
        body: { current_password, new_password },
      }),
    loginHistory: (limit = 20) => request<LoginHistoryEntry[]>(`/auth/login-history${query({ limit })}`),
  },
  users: {
    list: (params: {
      page?: number;
      page_size?: number;
      search?: string;
      is_active?: boolean;
      sort?: string;
      order?: string;
    }) => request<Page<ManagedUser>>(`/users${query(params)}`),
    create: (body: {
      email: string;
      password: string;
      full_name?: string;
      phone?: string;
      is_active: boolean;
    }) => request<ManagedUser>("/users", { method: "POST", body }),
    update: (
      id: number,
      body: Partial<{
        email: string;
        full_name: string | null;
        phone: string | null;
        is_active: boolean;
        avatar_id: string | null;
      }>
    ) => request<ManagedUser>(`/users/${id}`, { method: "PATCH", body }),
    remove: (id: number) => request<void>(`/users/${id}`, { method: "DELETE" }),
    setRoles: (
      id: number,
      roles: { role_id: number; company_id: number | null; site_id: number | null }[]
    ) => request<ManagedUser>(`/users/${id}/roles`, { method: "PUT", body: { roles } }),
    lock: (id: number, lock: boolean) =>
      request<ManagedUser>(`/users/${id}/lock`, { method: "POST", body: { lock } }),
    resetPassword: (id: number, newPassword: string) =>
      request<ManagedUser>(`/users/${id}/reset-password`, {
        method: "POST",
        body: { new_password: newPassword },
      }),
  },
  roles: {
    list: (companyId?: number | null) => request<Role[]>(`/roles${query({ company_id: companyId })}`),
    matrix: (companyId?: number | null) =>
      request<PermissionMatrix>(`/roles/matrix${query({ company_id: companyId })}`),
    permissions: () => request<Permission[]>("/permissions"),
    create: (body: {
      code: string;
      name: string;
      description?: string | null;
      company_id?: number | null;
      permissions: string[];
    }) => request<Role>("/roles", { method: "POST", body }),
    update: (id: number, body: Partial<{ name: string; description: string | null; is_active: boolean }>) =>
      request<Role>(`/roles/${id}`, { method: "PATCH", body }),
    setPermissions: (id: number, permissions: string[]) =>
      request<Role>(`/roles/${id}/permissions`, { method: "PUT", body: { permissions } }),
    remove: (id: number) => request<void>(`/roles/${id}`, { method: "DELETE" }),
  },
  categories: {
    list: (tree = true, includeInactive = false) =>
      request<Category[]>(`/categories${query({ tree, include_inactive: includeInactive })}`),
    create: (body: CategoryInput) => request<Category>("/categories", { method: "POST", body }),
    update: (id: number, body: Partial<CategoryInput>) =>
      request<Category>(`/categories/${id}`, { method: "PATCH", body }),
    remove: (id: number) => request<void>(`/categories/${id}`, { method: "DELETE" }),
  },
  organization: {
    warehouses: (siteId?: number | null) => request<Warehouse[]>(`/warehouses${query({ site_id: siteId })}`),
    company: (id: number) => request<Company>(`/companies/${id}`),
    currencies: () => request<Currency[]>("/currencies"),
  },
  customers: {
    list: (params: CustomerQuery) => request<Page<Customer>>(`/customers${query(params)}`),
    get: (id: number) => request<Customer>(`/customers/${id}`),
    create: (body: CustomerInput) => request<Customer>("/customers", { method: "POST", body }),
    update: (id: number, body: Partial<CustomerInput>) =>
      request<Customer>(`/customers/${id}`, { method: "PATCH", body }),
    remove: (id: number) => request<void>(`/customers/${id}`, { method: "DELETE" }),
    invoices: (id: number) =>
      request<{ items: CustomerInvoiceRow[] }>(`/customers/${id}/invoices`),
    payments: (id: number) =>
      request<{ items: CustomerPaymentRow[] }>(`/customers/${id}/payments`),
    statement: (id: number, dateFrom?: string | null, dateTo?: string | null) =>
      request<CustomerStatement>(
        `/customers/${id}/statement${query({ date_from: dateFrom, date_to: dateTo })}`
      ),
    aging: (id: number, asOf?: string | null) =>
      request<CustomerAging>(`/customers/${id}/aging${query({ as_of: asOf })}`),
    agingAll: (asOf?: string | null) =>
      request<CustomerAging>(`/customers/aging${query({ as_of: asOf })}`),
    pay: (id: number, body: CustomerPaymentInput) =>
      request<CustomerPaymentResult>(`/customers/${id}/payments`, { method: "POST", body }),
  },
  stock: {
    levels: (params: StockLevelQuery) => request<Page<StockLevel>>(`/stock/levels${query(params)}`),
    movements: (params: StockMovementQuery) => request<Page<StockMovement>>(`/stock/movements${query(params)}`),
    alerts: (expiryDays = 30) => request<StockAlerts>(`/stock/alerts${query({ expiry_days: expiryDays })}`),
    adjust: (body: StockAdjustmentInput) =>
      request<StockAdjustmentResult>("/stock/adjustments", { method: "POST", body }),
  },
  suppliers: {
    list: (params: SupplierQuery) => request<Page<SupplierListRow>>(`/suppliers${query(params)}`),
    get: (id: number) => request<SupplierDetail>(`/suppliers/${id}`),
    create: (body: SupplierInput) => request<SupplierDetail>("/suppliers", { method: "POST", body }),
    update: (id: number, body: Partial<SupplierInput>) =>
      request<SupplierDetail>(`/suppliers/${id}`, { method: "PATCH", body }),
    remove: (id: number) => request<void>(`/suppliers/${id}`, { method: "DELETE" }),
    linkProduct: (
      id: number,
      body: {
        product_id: number;
        supplier_reference?: string | null;
        purchase_price?: string | number | null;
        lead_time_days?: number | null;
        min_order_quantity?: string | number | null;
        is_primary: boolean;
      }
    ) => request<SupplierProductLink>(`/suppliers/${id}/products`, { method: "POST", body }),
    unlinkProduct: (id: number, linkId: number) =>
      request<void>(`/suppliers/${id}/products/${linkId}`, { method: "DELETE" }),
    aging: (id: number) => request<SupplierAging>(`/suppliers/${id}/aging`),
    statement: (id: number, dateFrom?: string | null) =>
      request<SupplierStatement>(`/suppliers/${id}/statement${query({ date_from: dateFrom })}`),
  },
  purchasing: {
    orders: (params: {
      supplier_id?: number;
      page?: number;
      page_size?: number;
      status?: string;
      search?: string;
      date_from?: string;
      date_to?: string;
    }) => request<Page<PurchaseOrder>>(`/purchase-orders${query(params)}`),
    order: (id: number) => request<PurchaseOrder>(`/purchase-orders/${id}`),
    createOrder: (body: PurchaseOrderInput) =>
      request<PurchaseOrder>("/purchase-orders", { method: "POST", body }),
    updateOrder: (id: number, body: Partial<PurchaseOrderInput>) =>
      request<PurchaseOrder>(`/purchase-orders/${id}`, { method: "PATCH", body }),
    transition: (id: number, status: string, reason?: string | null) =>
      request<{ id: number; code: string; status: string }>(`/purchase-orders/${id}/transition`, {
        method: "POST",
        body: { status, reason: reason ?? null },
      }),
    receipts: (params: { purchase_order_id?: number; page?: number; page_size?: number }) =>
      request<Page<PurchaseReceipt>>(`/receipts${query(params)}`),
    createReceipt: (
      orderId: number,
      body: {
        lines: { purchase_order_line_id: number; quantity_received: string | number }[];
        notes?: string | null;
        warehouse_id?: number | null;
      }
    ) => request<PurchaseReceipt>(`/purchase-orders/${orderId}/receipts`, { method: "POST", body }),
    validateReceipt: (receiptId: number) =>
      request<{ id: number; code: string; status: string }>(`/receipts/${receiptId}/validate`, {
        method: "POST",
      }),
    pdf: (id: number, code: string) => download(`/purchase-orders/${id}.pdf`, `${code}.pdf`),
    invoices: (params: { supplier_id?: number; page?: number; page_size?: number; status?: string }) =>
      request<Page<SupplierInvoice>>(`/invoices${query(params)}`),
    payments: (params: { supplier_id?: number; page?: number; page_size?: number }) =>
      request<Page<SupplierPaymentRow>>(`/payments${query(params)}`),
    aging: (asOf?: string | null) => request<AgingSummary>(`/aging${query({ as_of: asOf })}`),
  },
  products: {
    list: (params: ProductQuery) => request<Page<Product>>(`/products${query(params)}`),
    get: (id: number) => request<Product>(`/products/${id}`),
    scan: (code: string) => request<Product>(`/products/scan${query({ code })}`),
    create: (body: ProductInput) => request<Product>("/products", { method: "POST", body }),
    update: (id: number, body: Partial<ProductInput>) =>
      request<Product>(`/products/${id}`, { method: "PATCH", body }),
    remove: (id: number) => request<void>(`/products/${id}`, { method: "DELETE" }),
    uploadImage: (id: number, file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      return request<Product>(`/products/${id}/image`, { method: "POST", formData });
    },
    removeImage: (id: number) => request<Product>(`/products/${id}/image`, { method: "DELETE" }),
    generateBarcode: (id: number) => request<Product>(`/products/${id}/barcode`, { method: "POST" }),
    barcodeUrl: (id: number, format: "png" | "svg" = "png") => `${BASE}/products/${id}/barcode.${format}`,
    qrUrl: (id: number, format: "png" | "svg" = "png") => `${BASE}/products/${id}/qrcode.${format}`,
    sheetFormats: () => request<SheetFormat[]>("/products/sheet-formats"),
    /** Charge une ressource protégée (code-barres, QR) en blob authentifié. */
    assetUrl: async (path: string) => {
      const blob = await fetchBlob(path);
      return URL.createObjectURL(blob);
    },
    labelsPdf: async (items: { product_id: number; quantity: number }[], sheetFormat: string | null) => {
      const token = useAuthStore.getState().accessToken;
      const res = await fetch(`${BASE}/products/labels.pdf`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ items, sheet_format: sheetFormat }),
      });
      if (!res.ok) throw await parseError(res);
      // Au-delà du seuil configuré, l'API répond 202 + job_id (génération arq).
      if ((res.headers.get("content-type") ?? "").includes("application/json")) {
        const data = (await res.json()) as { job_id: string | null };
        return { mode: "async" as const, jobId: data.job_id };
      }
      openBlob(await res.blob());
      return { mode: "sync" as const, jobId: null };
    },
    exportCsv: (params: ProductQuery) =>
      download(`/products/export.csv${query({ search: params.search, category_id: params.category_id })}`, "articles.csv"),
    exportXlsx: (params: ProductQuery) =>
      download(`/products/export.xlsx${query({ search: params.search, category_id: params.category_id })}`, "articles.xlsx"),
    import: (file: File, partial = false) => {
      const formData = new FormData();
      formData.append("file", file);
      return request<ImportReport>(`/products/import${query({ partial })}`, { method: "POST", formData });
    },
  },
};
