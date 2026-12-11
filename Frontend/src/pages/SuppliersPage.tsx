import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { Link } from "react-router-dom";
import { Pencil, Plus, Scale, Search, Trash2, Users } from "lucide-react";

import { api, ApiError } from "@/api/client";
import type { SupplierDetail, SupplierListRow } from "@/api/types";
import { DataTable } from "@/components/DataTable";
import { SupplierFormDialog } from "@/components/suppliers/SupplierFormDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useMoney } from "@/hooks/use-money";
import { usePermissions } from "@/hooks/use-permissions";

const PAGE_SIZE = 25;

export function SuppliersPage() {
  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const { formatMoney } = useMoney();

  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [activeFilter, setActiveFilter] = useState<"all" | "active" | "inactive">("all");
  const [page, setPage] = useState(1);
  const [sorting, setSorting] = useState<SortingState>([{ id: "name", desc: false }]);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<SupplierDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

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
    page,
    page_size: PAGE_SIZE,
    search: debouncedSearch || undefined,
    is_active: activeFilter === "all" ? undefined : activeFilter === "active",
    sort,
    order,
  };

  const suppliersQuery = useQuery({
    queryKey: ["suppliers", "list", filters],
    queryFn: () => api.suppliers.list(filters),
  });

  const items = suppliersQuery.data?.items ?? [];
  const total = suppliersQuery.data?.total ?? 0;
  const pages = suppliersQuery.data?.pages ?? 0;

  const openEdit = useMutation({
    mutationFn: (id: number) => api.suppliers.get(id),
    onSuccess: (detail) => {
      setEditing(detail);
      setFormOpen(true);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Chargement impossible"),
  });

  const remove = useMutation({
    mutationFn: (id: number) => api.suppliers.remove(id),
    onSuccess: () => {
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ["suppliers"] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Suppression impossible"),
  });

  const columns = useMemo<ColumnDef<SupplierListRow, unknown>[]>(
    () => [
      {
        id: "code",
        accessorKey: "code",
        header: "Code",
        enableSorting: true,
        cell: ({ row }) => <span className="font-mono text-xs">{row.original.code}</span>,
      },
      {
        id: "name",
        accessorKey: "name",
        header: "Fournisseur",
        enableSorting: true,
        cell: ({ row }) => (
          <Link to={`/fournisseurs/${row.original.id}`} className="font-medium hover:underline">
            {row.original.name}
          </Link>
        ),
      },
      {
        id: "email",
        accessorKey: "email",
        header: "email",
        enableSorting: false,
        cell: ({ row }) => <span className="text-xs text-muted-foreground">{row.original.email ?? "—"}</span>,
      },
      {
        id: "fiscal_id",
        header: "NIF",
        enableSorting: false,
        cell: ({ row }) => <span className="font-mono text-xs">{row.original.fiscal_id ?? "—"}</span>,
      },
      {
        id: "payment_terms_days",
        header: "Délai",
        enableSorting: false,
        cell: ({ row }) => <span className="tabular-nums">{row.original.payment_terms_days} j</span>,
      },
      {
        id: "credit_limit",
        header: "Plafond",
        enableSorting: false,
        cell: ({ row }) => <span className="tabular-nums">{formatMoney(row.original.credit_limit)}</span>,
      },
      {
        id: "outstanding_balance",
        header: "Solde dû",
        enableSorting: false,
        cell: ({ row }) => (
          <span className="font-medium tabular-nums">{formatMoney(row.original.outstanding_balance)}</span>
        ),
      },
      {
        id: "is_active",
        accessorKey: "is_active",
        header: "Statut",
        enableSorting: false,
        cell: ({ row }) => (
          <Badge variant={row.original.is_active ? "default" : "outline"}>
            {row.original.is_active ? "Actif" : "Inactif"}
          </Badge>
        ),
      },
      {
        id: "actions",
        header: "",
        enableSorting: false,
        cell: ({ row }) => (
          <div className="flex justify-end gap-1">
            <Button variant="ghost" size="icon" asChild aria-label={`Fiche ${row.original.name}`}>
              <Link to={`/fournisseurs/${row.original.id}`}>
                <Users className="h-4 w-4" />
              </Link>
            </Button>
            {can("suppliers:update") && (
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Modifier ${row.original.name}`}
                onClick={() => openEdit.mutate(row.original.id)}
              >
                <Pencil className="h-4 w-4" />
              </Button>
            )}
            {can("suppliers:delete") && (
              <Button
                variant="ghost"
                size="icon"
                className="text-destructive"
                aria-label={`Supprimer ${row.original.name}`}
                onClick={() => {
                  if (window.confirm(`Supprimer le fournisseur ${row.original.name} ?`)) {
                    remove.mutate(row.original.id);
                  }
                }}
              >
                <Trash2 className="h-4 w-4" />
              </Button>
            )}
          </div>
        ),
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [can, formatMoney]
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Fournisseurs</h1>
          <p className="text-sm text-muted-foreground">
            {total} fournisseur(s) — contacts, articles, commandes, factures et balance âgée.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {can("purchases:view") && (
            <Button variant="outline" asChild>
              <Link to="/fournisseurs/balance-agee">
                <Scale className="h-4 w-4" /> Balance âgée
              </Link>
            </Button>
          )}
          {can("suppliers:create") && (
            <Button
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
            >
              <Plus className="h-4 w-4" /> Nouveau fournisseur
            </Button>
          )}
        </div>
      </div>

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Rechercher (code, nom, email, NIF)…"
            className="pl-9"
            aria-label="Recherche"
          />
        </div>
        <select
          className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          value={activeFilter}
          onChange={(event) => {
            setActiveFilter(event.target.value as "all" | "active" | "inactive");
            setPage(1);
          }}
          aria-label="Filtrer par statut"
        >
          <option value="all">Tous les statuts</option>
          <option value="active">Actifs</option>
          <option value="inactive">Inactifs</option>
        </select>
      </div>

      {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

      <DataTable
        columns={columns}
        data={items}
        total={total}
        page={suppliersQuery.data?.page ?? page}
        pageSize={PAGE_SIZE}
        pages={pages}
        isLoading={suppliersQuery.isLoading}
        sorting={sorting}
        onSortingChange={(next) => {
          setSorting(next);
          setPage(1);
        }}
        onPageChange={setPage}
        emptyMessage="Aucun fournisseur trouvé"
      />

      <SupplierFormDialog open={formOpen} onOpenChange={setFormOpen} supplier={editing} />
    </div>
  );
}
