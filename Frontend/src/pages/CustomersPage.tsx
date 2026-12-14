import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { Link } from "react-router-dom";
import { Download, Pencil, Plus, Search, Trash2, UserRound } from "lucide-react";

import { api, ApiError } from "@/api/client";
import type { Customer } from "@/api/types";
import { DataTable } from "@/components/DataTable";
import { CustomerFormDialog } from "@/components/customers/CustomerFormDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useMoney } from "@/hooks/use-money";
import { usePermissions } from "@/hooks/use-permissions";
import { downloadCsv } from "@/lib/csv";
import { toNumber } from "@/lib/money";

const PAGE_SIZE = 25;

const TYPE_LABELS: Record<string, string> = {
  individual: "Particulier",
  company: "Entreprise",
  government: "Administration",
};

export function CustomersPage() {
  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const { formatMoney } = useMoney();

  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [activeFilter, setActiveFilter] = useState<"all" | "active" | "inactive">("all");
  const [page, setPage] = useState(1);
  const [sorting, setSorting] = useState<SortingState>([{ id: "name", desc: false }]);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Customer | null>(null);
  const [error, setError] = useState<string | null>(null);

  const canBalances = can("customers:view_balances");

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
    type: typeFilter || undefined,
    is_active: activeFilter === "all" ? undefined : activeFilter === "active",
    sort,
    order,
  };

  const customersQuery = useQuery({
    queryKey: ["customers", "list", filters],
    queryFn: () => api.customers.list(filters),
  });

  const items = customersQuery.data?.items ?? [];
  const total = customersQuery.data?.total ?? 0;
  const pages = customersQuery.data?.pages ?? 0;

  const remove = useMutation({
    mutationFn: (id: number) => api.customers.remove(id),
    onSuccess: () => {
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ["customers"] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Suppression impossible"),
  });

  const exportCsv = async () => {
    try {
      const data = await api.customers.list({ ...filters, page: 1, page_size: 200 });
      downloadCsv(
        `clients-${new Date().toISOString().slice(0, 10)}.csv`,
        [
          "Code",
          "Nom",
          "Type",
          "Email",
          "Téléphone",
          "NIF",
          "RCCM",
          "Conditions",
          "Délai (j)",
          "Plafond de crédit",
          "Référence externe",
          "Actif",
        ],
        data.items.map((customer) => [
          customer.code,
          customer.name,
          TYPE_LABELS[customer.type] ?? customer.type,
          customer.email ?? "",
          customer.phone ?? "",
          customer.fiscal_id ?? "",
          customer.rccm ?? "",
          customer.payment_terms ?? "",
          customer.payment_terms_days,
          customer.credit_limit,
          customer.external_id ?? "",
          customer.is_active ? "1" : "0",
        ])
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Export impossible");
    }
  };

  const formatBalance = (value: Customer["balance"]) => {
    const amount = toNumber(value);
    return amount === null || amount === 0 ? "—" : formatMoney(value);
  };

  const columns = useMemo<ColumnDef<Customer, unknown>[]>(() => {
    const base: ColumnDef<Customer, unknown>[] = [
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
        header: "Client",
        enableSorting: true,
        cell: ({ row }) => (
          <Link to={`/clients/${row.original.id}`} className="font-medium hover:underline">
            {row.original.name}
          </Link>
        ),
      },
      {
        id: "type",
        header: "Type",
        enableSorting: false,
        cell: ({ row }) => (
          <span className="text-xs text-muted-foreground">
            {TYPE_LABELS[row.original.type] ?? row.original.type}
          </span>
        ),
      },
      {
        id: "email",
        header: "Email",
        enableSorting: false,
        cell: ({ row }) => <span className="text-xs text-muted-foreground">{row.original.email ?? "—"}</span>,
      },
      {
        id: "phone",
        header: "Téléphone",
        enableSorting: false,
        cell: ({ row }) => <span className="text-xs text-muted-foreground">{row.original.phone ?? "—"}</span>,
      },
    ];

    if (canBalances) {
      base.push({
        id: "balance",
        header: "Solde",
        enableSorting: false,
        cell: ({ row }) => (
          <span className="font-medium tabular-nums">{formatBalance(row.original.balance)}</span>
        ),
      });
    }

    base.push(
      {
        id: "is_active",
        header: "Statut",
        enableSorting: false,
        cell: ({ row }) => (
          <div className="flex items-center gap-1">
            <Badge variant={row.original.is_active ? "default" : "outline"}>
              {row.original.is_active ? "Actif" : "Inactif"}
            </Badge>
            {row.original.is_passage && <Badge variant="secondary">Passage</Badge>}
          </div>
        ),
      },
      {
        id: "actions",
        header: "",
        enableSorting: false,
        cell: ({ row }) => (
          <div className="flex justify-end gap-1">
            <Button variant="ghost" size="icon" asChild aria-label={`Fiche ${row.original.name}`}>
              <Link to={`/clients/${row.original.id}`}>
                <UserRound className="h-4 w-4" />
              </Link>
            </Button>
            {!row.original.is_passage && can("customers:update") && (
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Modifier ${row.original.name}`}
                onClick={() => {
                  setEditing(row.original);
                  setFormOpen(true);
                }}
              >
                <Pencil className="h-4 w-4" />
              </Button>
            )}
            {!row.original.is_passage && can("customers:delete") && (
              <Button
                variant="ghost"
                size="icon"
                className="text-destructive"
                aria-label={`Supprimer ${row.original.name}`}
                onClick={() => {
                  if (window.confirm(`Supprimer le client ${row.original.name} ?`)) remove.mutate(row.original.id);
                }}
              >
                <Trash2 className="h-4 w-4" />
              </Button>
            )}
          </div>
        ),
      }
    );
    return base;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [can, canBalances, formatMoney]);

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Clients</h1>
          <p className="text-sm text-muted-foreground">
            {total} client(s) — coordonnées, factures, paiements, relevé et balance âgée.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {can("customers:export") && (
            <Button variant="outline" onClick={() => void exportCsv()}>
              <Download className="h-4 w-4" /> Exporter en CSV
            </Button>
          )}
          {can("customers:create") && (
            <Button
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
            >
              <Plus className="h-4 w-4" /> Nouveau client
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
            placeholder="Rechercher (code, nom, email, téléphone, NIF)…"
            className="pl-9"
            aria-label="Recherche"
          />
        </div>
        <select
          className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          value={typeFilter}
          onChange={(event) => {
            setTypeFilter(event.target.value);
            setPage(1);
          }}
          aria-label="Filtrer par type"
        >
          <option value="">Tous les types</option>
          <option value="individual">Particuliers</option>
          <option value="company">Entreprises</option>
          <option value="government">Administrations</option>
        </select>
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
        page={customersQuery.data?.page ?? page}
        pageSize={PAGE_SIZE}
        pages={pages}
        isLoading={customersQuery.isLoading}
        sorting={sorting}
        onSortingChange={(next) => {
          setSorting(next);
          setPage(1);
        }}
        onPageChange={setPage}
        emptyMessage="Aucun client trouvé"
      />

      <CustomerFormDialog open={formOpen} onOpenChange={setFormOpen} customer={editing} />
    </div>
  );
}
