import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { FileDown, Plus } from "lucide-react";

import { api } from "@/api/client";
import type { PurchaseOrder } from "@/api/types";
import { DataTable } from "@/components/DataTable";
import {
  ORDER_STATUS,
  PurchaseOrderDetailDialog,
  statusVariant,
} from "@/components/purchases/PurchaseOrderDetailDialog";
import { PurchaseOrderFormDialog } from "@/components/purchases/PurchaseOrderFormDialog";
import { ReceiptDialog } from "@/components/purchases/ReceiptDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useMoney } from "@/hooks/use-money";
import { usePermissions } from "@/hooks/use-permissions";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 25;

function formatDate(value: string | null | undefined) {
  return value ? new Date(value).toLocaleDateString("fr-FR") : "—";
}

type Tab = "orders" | "receipts";

export function PurchaseOrdersPage() {
  const { can } = usePermissions();
  const { formatMoney, formatQuantity } = useMoney();

  const [tab, setTab] = useState<Tab>("orders");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [supplierId, setSupplierId] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(1);
  const [sorting] = useState<SortingState>([]);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<PurchaseOrder | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [receiving, setReceiving] = useState<PurchaseOrder | null>(null);
  const [receiptOpen, setReceiptOpen] = useState(false);

  const suppliersQuery = useQuery({
    queryKey: ["suppliers", "options"],
    queryFn: () => api.suppliers.list({ page_size: 200, is_active: true, sort: "name", order: "asc" }),
    enabled: can("suppliers:view"),
  });

  const ordersQuery = useQuery({
    queryKey: ["purchase-orders", { search, status, supplierId, dateFrom, dateTo, page }],
    queryFn: () =>
      api.purchasing.orders({
        page,
        page_size: PAGE_SIZE,
        search: search || undefined,
        status: status || undefined,
        supplier_id: supplierId ? Number(supplierId) : undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      }),
    enabled: tab === "orders",
  });

  const receiptsQuery = useQuery({
    queryKey: ["receipts", page],
    queryFn: () => api.purchasing.receipts({ page, page_size: PAGE_SIZE }),
    enabled: tab === "receipts",
  });

  const orders = ordersQuery.data?.items ?? [];
  const pages = ordersQuery.data?.pages ?? 0;

  const columns = useMemo<ColumnDef<PurchaseOrder, unknown>[]>(
    () => [
      {
        id: "code",
        header: "Code",
        cell: ({ row }) => (
          <button
            type="button"
            className="font-mono text-xs font-medium hover:underline"
            aria-label={`Ouvrir ${row.original.code}`}
            onClick={() => {
              setSelectedId(row.original.id);
              setDetailOpen(true);
            }}
          >
            {row.original.code}
          </button>
        ),
      },
      {
        id: "supplier",
        header: "Fournisseur",
        cell: ({ row }) => <span className="text-sm">{row.original.supplier_name ?? "—"}</span>,
      },
      {
        id: "status",
        header: "Statut",
        cell: ({ row }) => (
          <Badge variant={statusVariant(row.original.status)}>{ORDER_STATUS[row.original.status] ?? row.original.status}</Badge>
        ),
      },
      {
        id: "ordered_at",
        header: "Commandé le",
        cell: ({ row }) => <span className="text-xs">{formatDate(row.original.ordered_at)}</span>,
      },
      {
        id: "expected",
        header: "Prévu le",
        cell: ({ row }) => <span className="text-xs">{formatDate(row.original.expected_at)}</span>,
      },
      {
        id: "total",
        header: "Total TTC",
        cell: ({ row }) => (
          <span className="text-right font-medium tabular-nums">{formatMoney(row.original.total_amount)}</span>
        ),
      },
      {
        id: "actions",
        header: "",
        cell: ({ row }) => (
          <div className="flex justify-end">
            <Button
              variant="ghost"
              size="icon"
              aria-label={`PDF ${row.original.code}`}
              onClick={() => void api.purchasing.pdf(row.original.id, row.original.code)}
            >
              <FileDown className="h-4 w-4" />
            </Button>
          </div>
        ),
      },
    ],
    [formatMoney]
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Bons de commande</h1>
          <p className="text-sm text-muted-foreground">Commandes fournisseurs, réceptions et statuts.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {can("purchases:create") && (
            <Button
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
            >
              <Plus className="h-4 w-4" /> Nouveau bon de commande
            </Button>
          )}
        </div>
      </div>

      <div role="tablist" aria-label="Achats" className="flex gap-1 rounded-xl border p-1">
        {[
          { id: "orders" as Tab, label: "Bons de commande" },
          { id: "receipts" as Tab, label: "Réceptions" },
        ].map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => {
              setTab(item.id);
              setPage(1);
            }}
            className={cn(
              "rounded-lg px-3 py-1.5 text-sm font-medium transition-colors",
              tab === item.id ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-muted"
            )}
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === "orders" ? (
        <>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
            <Input
              aria-label="Recherche"
              placeholder="Rechercher un code, une référence…"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(1);
              }}
            />
            <select
              aria-label="Filtrer par statut"
              className="h-9 rounded-md border border-input bg-background px-3 text-sm"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value);
                setPage(1);
              }}
            >
              <option value="">Tous les statuts</option>
              {Object.entries(ORDER_STATUS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <select
              aria-label="Filtrer par fournisseur"
              className="h-9 rounded-md border border-input bg-background px-3 text-sm"
              value={supplierId}
              onChange={(event) => {
                setSupplierId(event.target.value);
                setPage(1);
              }}
            >
              <option value="">Tous les fournisseurs</option>
              {(suppliersQuery.data?.items ?? []).map((supplier) => (
                <option key={supplier.id} value={supplier.id}>
                  {supplier.name}
                </option>
              ))}
            </select>
            <Input
              aria-label="Du"
              type="date"
              value={dateFrom}
              onChange={(event) => {
                setDateFrom(event.target.value);
                setPage(1);
              }}
            />
            <Input
              aria-label="Au"
              type="date"
              value={dateTo}
              onChange={(event) => {
                setDateTo(event.target.value);
                setPage(1);
              }}
            />
          </div>

          <DataTable
            columns={columns}
            data={orders}
            total={ordersQuery.data?.total ?? 0}
            page={ordersQuery.data?.page ?? page}
            pageSize={PAGE_SIZE}
            pages={pages}
            isLoading={ordersQuery.isLoading}
            sorting={sorting}
            onSortingChange={() => undefined}
            onPageChange={setPage}
            emptyMessage="Aucun bon de commande"
          />
        </>
      ) : (
        <div className="rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Réception</TableHead>
                <TableHead>Bon de commande</TableHead>
                <TableHead>Statut</TableHead>
                <TableHead className="text-right">Quantité</TableHead>
                <TableHead className="text-right">Montant</TableHead>
                <TableHead>Reçue le</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(receiptsQuery.data?.items ?? []).length === 0 ? (
                <TableRow>
                  <TableCell colSpan={6} className="h-24 text-center text-sm text-muted-foreground">
                    Aucune réception
                  </TableCell>
                </TableRow>
              ) : (
                (receiptsQuery.data?.items ?? []).map((receipt) => (
                  <TableRow key={receipt.id}>
                    <TableCell className="font-mono text-xs">{receipt.code}</TableCell>
                    <TableCell className="font-mono text-xs">#{receipt.purchase_order_id}</TableCell>
                    <TableCell>
                      <Badge variant={receipt.status === "validated" ? "default" : "outline"}>
                        {receipt.status === "validated" ? "Validée" : "Brouillon"}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{formatQuantity(receipt.total_quantity)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatMoney(receipt.total_amount)}</TableCell>
                    <TableCell className="text-xs">{formatDate(receipt.received_at)}</TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </div>
      )}

      <PurchaseOrderFormDialog open={formOpen} onOpenChange={setFormOpen} order={editing} />
      <PurchaseOrderDetailDialog
        orderId={selectedId}
        open={detailOpen}
        onOpenChange={setDetailOpen}
        onEdit={(order) => {
          setDetailOpen(false);
          setEditing(order);
          setFormOpen(true);
        }}
        onReceive={(order) => {
          setDetailOpen(false);
          setReceiving(order);
          setReceiptOpen(true);
        }}
      />
      <ReceiptDialog
        order={receiving}
        open={receiptOpen}
        onOpenChange={setReceiptOpen}
        onDone={() => void ordersQuery.refetch()}
      />
    </div>
  );
}
