import { useCallback, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { SlidersHorizontal } from "lucide-react";

import { api } from "@/api/client";
import type { StockLevel } from "@/api/types";
import { AdjustmentDialog } from "@/components/stock/AdjustmentDialog";
import { DataTable } from "@/components/DataTable";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { useMoney } from "@/hooks/use-money";
import { usePermissions } from "@/hooks/use-permissions";
import { useWarehouses } from "@/hooks/use-warehouses";

const PAGE_SIZE = 25;

/** Niveaux de stock par dépôt : sélecteur de dépôt, recherche, filtre stock bas. */
export function LevelsTab() {
  const { can } = usePermissions();
  const { formatMoney, formatQuantity } = useMoney();
  const warehousesQuery = useWarehouses();
  const warehouses = useMemo(() => warehousesQuery.data ?? [], [warehousesQuery.data]);

  const [warehouseId, setWarehouseId] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [lowStock, setLowStock] = useState(false);
  const [page, setPage] = useState(1);
  const [sorting, setSorting] = useState<SortingState>([{ id: "name", desc: false }]);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [target, setTarget] = useState<{ id: number; code: string; name: string } | null>(null);

  // Dépôt par défaut : le premier du site actif.
  useEffect(() => {
    if (warehouseId === null && warehouses.length > 0) setWarehouseId(warehouses[0].id);
  }, [warehouses, warehouseId]);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(search);
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  const sort = sorting[0]?.id ?? "name";
  const order = sorting[0]?.desc ? "desc" : "asc";
  const filters = {
    warehouse_id: warehouseId,
    search: debouncedSearch || undefined,
    low_stock: lowStock || undefined,
    page,
    page_size: PAGE_SIZE,
    sort,
    order,
  };

  const levelsQuery = useQuery({
    queryKey: ["stock", "levels", filters],
    queryFn: () => api.stock.levels(filters),
  });

  const openAdjust = useCallback((product: { id: number; code: string; name: string } | null) => {
    setTarget(product);
    setDialogOpen(true);
  }, []);

  const columns = useMemo<ColumnDef<StockLevel, unknown>[]>(
    () => [
      {
        id: "name",
        accessorKey: "product_name",
        header: "Article",
        enableSorting: true,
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
        cell: ({ row }) => (
          <span className="text-xs text-muted-foreground">
            {row.original.warehouse_code} — {row.original.warehouse_name}
          </span>
        ),
      },
      {
        id: "quantity",
        accessorKey: "quantity",
        header: "Quantité",
        enableSorting: true,
        cell: ({ row }) => (
          <span className={row.original.is_low ? "font-semibold tabular-nums text-destructive" : "tabular-nums"}>
            {formatQuantity(row.original.quantity)} {row.original.unit_of_measure}
          </span>
        ),
      },
      {
        id: "reserved",
        header: "Réservé",
        enableSorting: false,
        cell: ({ row }) => <span className="tabular-nums text-muted-foreground">{formatQuantity(row.original.quantity_reserved)}</span>,
      },
      {
        id: "available",
        header: "Disponible",
        enableSorting: false,
        cell: ({ row }) => <span className="tabular-nums">{formatQuantity(row.original.available)}</span>,
      },
      {
        id: "average_cost",
        header: "CMUP",
        enableSorting: false,
        cell: ({ row }) => <span className="tabular-nums">{formatMoney(row.original.average_cost)}</span>,
      },
      {
        id: "value",
        header: "Valeur",
        enableSorting: false,
        cell: ({ row }) => <span className="tabular-nums">{formatMoney(row.original.value)}</span>,
      },
      {
        id: "stock_min",
        header: "Seuil",
        enableSorting: false,
        cell: ({ row }) => (
          <div className="flex items-center gap-2">
            <span className="tabular-nums text-muted-foreground">{formatQuantity(row.original.stock_min)}</span>
            {row.original.is_low && <Badge variant="destructive">Bas</Badge>}
          </div>
        ),
      },
      {
        id: "actions",
        header: "",
        enableSorting: false,
        cell: ({ row }) =>
          can("stock:create") ? (
            <div className="flex justify-end">
              <Button
                variant="ghost"
                size="sm"
                aria-label={`Ajuster ${row.original.product_name}`}
                onClick={() =>
                  openAdjust({
                    id: row.original.product_id,
                    code: row.original.product_code,
                    name: row.original.product_name,
                  })
                }
              >
                <SlidersHorizontal className="h-4 w-4" /> Ajuster
              </Button>
            </div>
          ) : null,
      },
    ],
    [can, formatMoney, formatQuantity, openAdjust]
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 lg:flex-row lg:items-center">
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

        <Input
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Rechercher un article (SKU, nom, code-barres)…"
          aria-label="Rechercher un article"
          className="min-w-0 flex-1"
        />

        <label className="flex shrink-0 items-center gap-2 whitespace-nowrap text-sm text-muted-foreground">
          <Checkbox
            checked={lowStock}
            aria-label="Stock bas"
            onCheckedChange={(checked) => {
              setLowStock(checked === true);
              setPage(1);
            }}
          />
          Stock bas
        </label>

        {can("stock:create") && (
          <Button className="shrink-0" onClick={() => openAdjust(null)}>
            <SlidersHorizontal className="h-4 w-4" /> Ajuster le stock
          </Button>
        )}
      </div>

      <DataTable
        columns={columns}
        data={levelsQuery.data?.items ?? []}
        total={levelsQuery.data?.total ?? 0}
        page={levelsQuery.data?.page ?? page}
        pageSize={PAGE_SIZE}
        pages={levelsQuery.data?.pages ?? 0}
        isLoading={levelsQuery.isLoading}
        sorting={sorting}
        onSortingChange={(next) => {
          setSorting(next);
          setPage(1);
        }}
        onPageChange={setPage}
        emptyMessage="Aucun niveau de stock pour ce filtre"
      />

      <AdjustmentDialog
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        warehouses={warehouses}
        defaultWarehouseId={warehouseId}
        product={target}
      />
    </div>
  );
}
