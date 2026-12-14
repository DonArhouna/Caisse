export interface UserProfile {
  id: number;
  username: string | null;
  email: string;
  phone: string | null;
  full_name: string | null;
  avatar_id: string | null;
  is_active: boolean;
  is_superuser: boolean;
  is_locked: boolean;
  must_change_password: boolean;
  locale: string;
  theme: string;
  last_login_at: string | null;
  created_at: string;
}

export interface SiteBrief {
  id: number;
  code: string;
  name: string;
}

export interface ContextOption {
  company_id: number;
  company_name: string;
  company_code: string;
  sites: SiteBrief[];
  /** Devise de la société : fournie par le contexte d'auth, sans droit organisation. */
  currency_code: string;
  currency_symbol: string;
  currency_decimals: number;
}

export interface ActiveContext {
  company_id: number | null;
  site_id: number | null;
}

export interface RoleBrief {
  id: number;
  code: string;
  name: string;
  company_id: number | null;
  site_id: number | null;
}

/** Le refresh token vit dans un cookie HttpOnly : jamais dans cette réponse. */
export interface TokenPair {
  access_token: string;
  token_type: string;
  expires_in: number;
  refresh_expires_in: number;
}

export interface LoginResponse extends TokenPair {
  user: UserProfile;
  context: ActiveContext;
  roles: RoleBrief[];
  permissions: string[];
  contexts: ContextOption[];
}

export interface MeResponse {
  user: UserProfile;
  context: ActiveContext;
  roles: RoleBrief[];
  permissions: string[];
  contexts: ContextOption[];
}

export interface UserRoleAssignment {
  id: number;
  role_id: number;
  role_code: string;
  role_name: string;
  company_id: number | null;
  site_id: number | null;
  is_active: boolean;
}

export interface ManagedUser {
  id: number;
  username: string | null;
  email: string;
  phone: string | null;
  full_name: string | null;
  avatar_id: string | null;
  is_active: boolean;
  is_superuser: boolean;
  is_locked: boolean;
  locked_until: string | null;
  must_change_password: boolean;
  last_login_at: string | null;
  locale: string;
  theme: string;
  created_at: string;
  roles: UserRoleAssignment[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface Permission {
  code: string;
  module: string;
  action: string;
  description: string | null;
}

export interface Role {
  id: number;
  code: string;
  name: string;
  description: string | null;
  company_id: number | null;
  is_system: boolean;
  is_active: boolean;
  created_at: string;
  permissions: string[];
}

export interface MatrixRow {
  permission: string;
  module: string;
  action: string;
  roles: Record<string, boolean>;
}

export interface PermissionMatrix {
  roles: Role[];
  permissions: Permission[];
  matrix: MatrixRow[];
}

export interface LoginHistoryEntry {
  id: number;
  success: boolean;
  failure_reason: string | null;
  ip_address: string | null;
  user_agent: string | null;
  logged_at: string;
}

// ── Catalogue ────────────────────────────────────────────────────────────

export interface Category {
  id: number;
  code: string;
  name: string;
  description: string | null;
  parent_id: number | null;
  color: string | null;
  icon: string | null;
  sort_order: number;
  depth: number;
  is_active: boolean;
  children: Category[];
}

export interface CategoryInput {
  code: string;
  name: string;
  description?: string | null;
  parent_id?: number | null;
  color?: string | null;
  icon?: string | null;
  sort_order: number;
  is_active: boolean;
}

export interface ProductVariant {
  id: number;
  code: string;
  name: string;
  attributes: string | null;
  barcode: string | null;
  price_override: string | null;
  is_active: boolean;
}

export interface Product {
  id: number;
  code: string;
  name: string;
  description: string | null;
  category_id: number | null;
  image_url: string | null;
  image_thumbnail_url: string | null;
  barcode: string | null;
  barcode_type: string;
  qr_payload: string | null;
  unit_of_measure: string;
  purchase_price: string | null;
  sale_price: string | null;
  sale_price_incl_tax: boolean;
  tax_code_id: string | null;
  supplier_id: number | null;
  stock_min: string | null;
  stock_max: string | null;
  stock_reorder: string | null;
  stock_quantity: string | null;
  tracks_expiry: boolean;
  expiry_date: string | null;
  shelf_life_days: number | null;
  has_variants: boolean;
  is_active: boolean;
  is_sold_by_unit: boolean;
  weight: string | null;
  volume: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
  variants: ProductVariant[];
}

export interface ProductInput {
  code: string;
  name: string;
  description?: string | null;
  category_id?: number | null;
  unit_of_measure: string;
  purchase_price?: string | null;
  sale_price?: string | null;
  sale_price_incl_tax: boolean;
  barcode?: string | null;
  stock_min?: string | null;
  stock_max?: string | null;
  stock_reorder?: string | null;
  tracks_expiry: boolean;
  expiry_date?: string | null;
  shelf_life_days?: number | null;
  is_active: boolean;
  is_sold_by_unit: boolean;
  notes?: string | null;
}

export interface SheetFormat {
  code: string;
  description: string;
  columns: number;
  rows: number;
}

export interface ImportIssue {
  line: number;
  field: string;
  message: string;
}

export interface ImportReport {
  created: number;
  updated: number;
  skipped: number;
  errors: ImportIssue[];
  preview: Record<string, unknown>[];
  ok: boolean;
}

// ── Organisation (dépôts, société, devises) ──────────────────────────────

/** Les montants et quantités de l'API arrivent en chaîne décimale ou en nombre. */
export type Numeric = string | number;

export interface Warehouse {
  id: number;
  code: string;
  site_id: number;
  name: string;
  description: string | null;
  address: string | null;
  is_active: boolean;
}

export interface Company {
  id: number;
  code: string;
  name: string;
  currency_code: string;
  is_active: boolean;
}

export interface Currency {
  id: number;
  code: string;
  name: string;
  symbol: string;
  decimals: number;
  thousands_sep: string;
  decimal_sep: string;
  is_active: boolean;
}

// ── Stock ────────────────────────────────────────────────────────────────

export interface StockLevel {
  product_id: number;
  product_code: string;
  product_name: string;
  unit_of_measure: string;
  warehouse_id: number;
  warehouse_code: string;
  warehouse_name: string;
  quantity: Numeric;
  quantity_reserved: Numeric;
  available: Numeric;
  /** Absent sans la permission `stock:view_costs` : affiché « — ». */
  average_cost?: Numeric | null;
  value?: Numeric | null;
  stock_min: Numeric | null;
  is_low: boolean;
}

export interface StockMovement {
  id: number;
  occurred_at: string;
  movement_type: string;
  product_id: number;
  product_code: string;
  product_name: string;
  warehouse_id: number;
  warehouse_code: string;
  quantity: Numeric;
  quantity_before: Numeric;
  quantity_after: Numeric;
  /** Absents sans la permission `stock:view_costs` : affichés « — ». */
  unit_cost?: Numeric | null;
  value?: Numeric | null;
  source_type: string | null;
  source_id: number | null;
  reference: string | null;
  user_id: number | null;
  notes: string | null;
}

export interface StockAlertRow {
  product_id: number;
  product_code: string;
  product_name: string;
  stock_min: Numeric | null;
  quantity: Numeric;
  expiry_date: string | null;
}

export interface StockAlerts {
  low_stock: StockAlertRow[];
  out_of_stock: StockAlertRow[];
  expiring_soon: StockAlertRow[];
  expiry_days: number;
}

export interface StockAdjustmentInput {
  product_id: number;
  warehouse_id: number;
  quantity: number;
  unit_cost?: number | null;
  notes?: string | null;
}

export interface StockAdjustmentResult {
  movement_id: number;
  quantity_before: Numeric;
  quantity_after: Numeric;
  level: { quantity: Numeric; average_cost: Numeric };
}

// ── Fournisseurs et achats ──────────────────────────────────────────────

export interface SupplierListRow {
  id: number;
  code: string;
  name: string;
  fiscal_id: string | null;
  email: string | null;
  payment_terms: string | null;
  payment_terms_days: number;
  credit_limit: Numeric;
  outstanding_balance: Numeric;
  currency_code: string | null;
  external_id: string | null;
  sage_sync_status: string;
  is_active: boolean;
}

export interface SupplierContact {
  id: number;
  name: string;
  role: string | null;
  email: string | null;
  phone: string | null;
  mobile: string | null;
  is_primary: boolean;
  notes: string | null;
}

export interface SupplierContactInput {
  name: string;
  role?: string | null;
  email?: string | null;
  phone?: string | null;
  mobile?: string | null;
  is_primary: boolean;
  notes?: string | null;
}

export interface SupplierProductLink {
  id: number;
  product_id: number;
  product_code: string;
  product_name: string;
  supplier_reference: string | null;
  /** Absent sans la permission `stock:view_costs` : affiché « — ». */
  purchase_price: Numeric | null;
  lead_time_days: number | null;
  min_order_quantity: Numeric;
  is_primary: boolean;
}

export interface SupplierDetail {
  id: number;
  code: string;
  name: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  mobile: string | null;
  address: string | null;
  city: string | null;
  country: string | null;
  postal_code: string | null;
  fiscal_id: string | null;
  accounting_account: string | null;
  bank_account: string | null;
  currency_code: string | null;
  payment_method_id: number | null;
  payment_terms: string | null;
  payment_terms_days: number;
  tax_regime_code: string | null;
  notes: string | null;
  credit_limit: Numeric;
  outstanding_balance: Numeric;
  is_active: boolean;
  external_id: string | null;
  sage_code: string | null;
  sage_sync_status: string;
  sage_last_sync_at: string | null;
  contacts: SupplierContact[];
  products?: SupplierProductLink[];
}

export interface SupplierInput {
  code: string;
  name: string;
  contact_name?: string | null;
  email?: string | null;
  phone?: string | null;
  mobile?: string | null;
  address?: string | null;
  city?: string | null;
  country?: string | null;
  postal_code?: string | null;
  fiscal_id?: string | null;
  accounting_account?: string | null;
  bank_account?: string | null;
  currency_code?: string | null;
  payment_terms?: string | null;
  payment_terms_days: number;
  tax_regime_code?: string | null;
  notes?: string | null;
  credit_limit?: string | number | null;
  external_id?: string | null;
  is_active?: boolean;
  contacts?: SupplierContactInput[] | null;
}

export interface PurchaseOrderLine {
  id: number;
  product_id: number;
  product_code: string;
  description: string | null;
  quantity: Numeric;
  quantity_received: Numeric;
  remaining: Numeric;
  /** Absents sans `stock:view_costs` : affichés « — ». */
  unit_price: Numeric | null;
  tax_rate: Numeric;
  line_total: Numeric | null;
}

export interface PurchaseOrder {
  id: number;
  code: string;
  supplier_id: number;
  supplier_name: string | null;
  site_id: number;
  warehouse_id: number;
  status: string;
  reference: string | null;
  notes: string | null;
  subtotal: Numeric | null;
  total_tax: Numeric | null;
  total_amount: Numeric | null;
  ordered_at: string | null;
  sent_at: string | null;
  expected_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  lines: PurchaseOrderLine[];
}

export interface PurchaseOrderLineInput {
  product_id: number;
  quantity: string | number;
  unit_price: string | number;
  tax_rate: string | number;
}

export interface PurchaseOrderInput {
  supplier_id: number;
  warehouse_id: number;
  reference?: string | null;
  notes?: string | null;
  expected_at?: string | null;
  lines: PurchaseOrderLineInput[];
}

export interface ReceiptLine {
  id: number;
  product_id: number;
  product_code: string;
  quantity_expected: Numeric;
  quantity_received: Numeric;
  unit_cost: Numeric | null;
  line_total: Numeric | null;
}

export interface PurchaseReceipt {
  id: number;
  code: string;
  purchase_order_id: number;
  supplier_id: number;
  warehouse_id: number;
  status: string;
  total_quantity: Numeric;
  total_amount: Numeric | null;
  received_at: string | null;
}

export interface SupplierInvoice {
  id: number;
  code: string;
  supplier_id: number;
  reference: string | null;
  status: string;
  issue_date: string | null;
  due_date: string | null;
  subtotal: Numeric | null;
  total_tax: Numeric | null;
  total_amount: Numeric | null;
  paid_amount: Numeric;
  remaining_amount: Numeric;
}

export interface SupplierPaymentRow {
  id: number;
  code: string;
  supplier_id: number;
  amount: Numeric;
  payment_date: string | null;
  reference: string | null;
}

/** Ligne de balance âgée : clés de tranche telles que renvoyées par l'API. */
export interface AgingRow {
  supplier_id: number;
  supplier_code: string;
  supplier_name: string;
  current: Numeric;
  "1-30": Numeric;
  "31-60": Numeric;
  "61-90": Numeric;
  "90+": Numeric;
  total: Numeric;
}

export interface AgingSummary {
  as_of: string;
  current: Numeric;
  bucket_1_30: Numeric;
  bucket_31_60: Numeric;
  bucket_61_90: Numeric;
  bucket_90_plus: Numeric;
  total: Numeric;
  suppliers: AgingRow[];
}

export interface SupplierAging {
  supplier_id: number;
  supplier_code: string | null;
  supplier_name: string | null;
  current: Numeric;
  bucket_1_30: Numeric;
  bucket_31_60: Numeric;
  bucket_61_90: Numeric;
  bucket_90_plus: Numeric;
  total: Numeric;
}

export interface SupplierStatement {
  supplier_id: number;
  balance: Numeric;
  total_invoiced: Numeric;
  total_paid: Numeric;
  invoices: SupplierInvoice[];
  payments: SupplierPaymentRow[];
}

// ── Clients ──────────────────────────────────────────────────────────────

export interface Customer {
  id: number;
  code: string;
  name: string;
  type: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  mobile: string | null;
  address: string | null;
  city: string | null;
  country: string | null;
  postal_code: string | null;
  fiscal_id: string | null;
  rccm: string | null;
  notes: string | null;
  payment_method_id: number | null;
  payment_terms: string | null;
  payment_terms_days: number;
  credit_limit: Numeric;
  is_active: boolean;
  is_passage: boolean;
  external_id: string | null;
  sage_code: string | null;
  sage_sync_status: string;
  sage_last_sync_at: string | null;
  /** Omis sans la permission `customers:view_balances`. */
  balance?: Numeric | null;
}

export interface CustomerInput {
  code?: string;
  name?: string;
  type?: string;
  contact_name?: string | null;
  email?: string | null;
  phone?: string | null;
  mobile?: string | null;
  address?: string | null;
  city?: string | null;
  country?: string | null;
  postal_code?: string | null;
  fiscal_id?: string | null;
  rccm?: string | null;
  notes?: string | null;
  payment_terms?: string | null;
  payment_terms_days?: number;
  credit_limit?: string | number | null;
  is_active?: boolean;
}

export interface CustomerInvoiceRow {
  id: number;
  code: string;
  status: string;
  issue_date: string | null;
  due_date: string | null;
  total_amount: Numeric;
  paid_amount: Numeric;
  credited_amount: Numeric;
  remaining_amount: Numeric;
}

export interface CustomerPaymentRow {
  id: number;
  invoice_id: number;
  invoice_code: string;
  amount: Numeric;
  payment_date: string;
  reference: string | null;
  payment_method_id: number | null;
  notes: string | null;
}

export interface CustomerPaymentInput {
  amount: string | number;
  payment_method_id?: number | null;
  reference?: string | null;
  notes?: string | null;
  is_deposit: boolean;
  allocations: { invoice_id: number; amount: string | number }[];
}

export interface CustomerPaymentResult {
  customer_id: number;
  amount: Numeric;
  allocated: Numeric;
  unallocated: Numeric;
  deposit_id: number | null;
  payment_date: string;
  balance?: Numeric;
}

export interface CustomerStatementEntry {
  date: string;
  type: "invoice" | "payment" | "credit_note";
  reference: string;
  debit: Numeric;
  credit: Numeric;
  balance: Numeric;
}

export interface CustomerStatement {
  customer_id: number;
  customer_code: string;
  date_from: string | null;
  date_to: string | null;
  total_invoiced: Numeric;
  total_paid: Numeric;
  balance: Numeric;
  entries: CustomerStatementEntry[];
}

export interface CustomerAgingRow {
  customer_id: number;
  customer_code: string | null;
  customer_name: string | null;
  current: Numeric;
  bucket_1_30: Numeric;
  bucket_31_60: Numeric;
  bucket_61_90: Numeric;
  bucket_90_plus: Numeric;
  total: Numeric;
}

export interface CustomerAging {
  as_of: string;
  current: Numeric;
  bucket_1_30: Numeric;
  bucket_31_60: Numeric;
  bucket_61_90: Numeric;
  bucket_90_plus: Numeric;
  total: Numeric;
  customers: CustomerAgingRow[];
}
