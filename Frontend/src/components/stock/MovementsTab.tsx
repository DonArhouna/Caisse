import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";

import { api } from "@/api/client";
import type { StockMovement } from "@/api/types";
import { DataTable } from "@/components/DataTable";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { useMoney } from "@/hooks/use-money";
import { useWarehouses } from "@/hooks/use-warehouses";

const PAGE_SIZE = 25;

const MOVEMENT_TYPES = [
  "receipt",
  "sale",
  "adjustment",
  "loss",
  "customer_return",
  "supplier_return",
  "transfer_out",
  "transfer_in",
  "inventory",
] as const;

const MOVEMENT_LABELS: Record<string, string> = {
  receipt: "Réception",
  sale: "Vente",
  adjustment: "Ajustement",
  loss: "Perte",
  customer_return: "Retour client",
  supplier_return: "Retour fournisseur",
  transfer_out: "Transfert sortant",
  transfer_in: "Transfert entrant",
  inventory: "Inventaire",
};

const dateFormat = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" });

function formatDate(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "—" : dateFormat.format(parsed);
}

/** Historique des mouvements : filtres serveur (article, dépôt, type, dates) + pagination. */
export function MovementsTab() {
  const { formatMoney, formatQuantity, formatSignedQuantity } = useMoney();
  const warehousesQuery = useWarehouses();
  const warehouses = useMemo(() => warehousesQuery.data ?? [], [warehousesQuery.data]);

  const [productId, setProductId] = useState<number | null>(null);
  const [productSearch, setProductSearch] = useState("");
  const [debouncedProductSearch, setDebouncedProductSearch] = useState("");
  const [warehouseId, setWarehouseId] = useState<number | null>(null);
  const [movementType, setMovementType] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedProductSearch(productSearch), 300);
    return () => clearTimeout(timer);
  }, [productSearch]);

  const productsQuery = useQuery({
    queryKey: ["stock-movement-products", debouncedProductSearch],
    queryFn: () => api.products.list({ page_size: 50, search: debouncedProductSearch || undefined }),
  });
  const products = useMemo(() => productsQuery.data?.items ?? [], [productsQuery.data]);

  const filters = {
    product_id: productId,
    warehouse_id: warehouseId,
    movement_type: movementType || undefined,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    page,
    page_size: PAGE_SIZE,
  };

  const movementsQuery = useQuery({
    queryKey: ["stock", "movements", filters],
    queryFn: () => api.stock.movements(filters),
  });

  const columns = useMemo<ColumnDef<StockMovement, unknown>[]>(
    () => [
      {
        id: "occurred_at",
        header: "Date",
        enableSorting: false,
        cell: ({ row }) => <span className="whitespace-nowrap text-xs">{formatDate(row.original.occurred_at)}</span>,
      },
      {
        id: "movement_type",
        header: "Type",
        enableSorting: false,
        cell: ({ row }) => (
          <Badge variant={row.original.movement_type === "adjustment" ? "secondary" : "outline"}>
            {MOVEMENT_LABELS[row.original.movement_type] ?? row.original.movement_type}
          </Badge>
        ),
      },
      {
        id: "product",
        header: "Article",
        enableSorting: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="truncate font-medium">{row.original.product_name}</p>
            <p className="font-mono text-xs text-muted-foreground">{row.original.product_code}</p>
          </div>
        ),
      },
      {
        id: "warehouse",
        header: "Dépôt",
        enableSorting: false,
        cell: ({ row }) => <span className="text-xs text-muted-foreground">{row.original.warehouse_code}</span>,
      },
      {
        id: "quantity",
        header: "Quantité",
        enableSorting: false,
        cell: ({ row }) => (
          <span
            className={
              Number(row.original.quantity) < 0 ? "font-semibold tabular-nums text-destructive" : "font-semibold tabular-nums"
            }
          >
            {formatSignedQuantity(row.original.quantity)}
          </span>
        ),
      },
      {
        id: "before_after",
        header: "Avant → après",
        enableSorting: false,
        cell: ({ row }) => (
          <span className="whitespace-nowrap tabular-nums text-xs text-muted-foreground">
            {formatQuantity(row.original.quantity_before)} → {formatQuantity(row.original.quantity_after)}
          </span>
        ),
      },
      {
        id: "unit_cost",
        header: "Coût unitaire",
        enableSorting: false,
        cell: ({ row }) => <span className="tabular-nums">{formatMoney(row.original.unit_cost)}</span>,
      },
      {
        id: "value",
        header: "Valeur",
        enableSorting: false,
        cell: ({ row }) => <span className="tabular-nums">{formatMoney(row.original.value)}</span>,
      },
      {
        id: "reference",
        header: "Référence",
        enableSorting: false,
        cell: ({ row }) => (
          <span className="whitespace-nowrap text-xs text-muted-foreground">{row.original.reference ?? row.original.notes ?? "—"}</span>
        ),
      },
    ],
    [formatMoney, formatQuantity, formatSignedQuantity]
  );

  return (
    <div className="space-y-3">
      <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
        <div className="space-y-2">
          <Input
            value={productSearch}
            onChange={(event) => setProductSearch(event.target.value)}
            placeholder="Rechercher un article…"
            aria-label="Rechercher un article"
          />
          <select
            className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
            value={productId ?? ""}
            onChange={(event) => {
              setProductId(event.target.value ? Number(event.target.value) : null);
              setPage(1);
            }}
            aria-label="Article"
          >
            <option value="">Tous les articles</option>
            {products.map((product) => (
              <option key={product.id} value={product.id}>
                {product.code} — {product.name}
              </option>
            ))}
          </select>
        </div>

        <select
          className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          value={warehouseId ?? ""}
          onChange={(event) => {
            setWarehouseId(event.target.value ? Number(event.target.value) : null);
            setPage(1);
          }}
          aria-label="Dépôt"
        >
          <option value="">Tous les dépôts</option>
          {warehouses.map((warehouse) => (
            <option key={warehouse.id} value={warehouse.id}>
              {warehouse.code} — {warehouse.name}
            </option>
          ))}
        </select>

        <select
          className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          value={movementType}
          onChange={(event) => {
            setMovementType(event.target.value);
            setPage(1);
          }}
          aria-label="Type de mouvement"
        >
          <option value="">Tous les types</option>
          {MOVEMENT_TYPES.map((type) => (
            <option key={type} value={type}>
              {MOVEMENT_LABELS[type]}
            </option>
          ))}
        </select>

        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          Du
          <Input
            type="date"
            value={dateFrom}
            onChange={(event) => {
              setDateFrom(event.target.value);
              setPage(1);
            }}
            aria-label="Date de début"
          />
        </label>

        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          Au
          <Input
            type="date"
            value={dateTo}
            onChange={(event) => {
              setDateTo(event.target.value);
              setPage(1);
            }}
            aria-label="Date de fin"
          />
        </label>
      </div>

      <DataTable
        columns={columns}
        data={movementsQuery.data?.items ?? []}
        total={movementsQuery.data?.total ?? 0}
        page={movementsQuery.data?.page ?? page}
        pageSize={PAGE_SIZE}
        pages={movementsQuery.data?.pages ?? 0}
        isLoading={movementsQuery.isLoading}
        sorting={[]}
        onSortingChange={() => undefined}
        onPageChange={setPage}
        emptyMessage="Aucun mouvement pour ce filtre"
      />
    </div>
  );
}
