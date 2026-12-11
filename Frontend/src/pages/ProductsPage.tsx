import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import {
  Download,
  Grid2x2,
  ImageOff,
  List,
  MoreHorizontal,
  Pencil,
  Plus,
  Printer,
  ScanLine,
  Search,
  Trash2,
} from "lucide-react";

import { api, ApiError, apiUrl } from "@/api/client";
import type { Category, Product } from "@/api/types";
import { DataTable } from "@/components/DataTable";
import { ImportExportDialog } from "@/components/products/ImportExportDialog";
import { LabelsDialog, type LabelTarget } from "@/components/products/LabelsDialog";
import { ProductFormDialog } from "@/components/products/ProductFormDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { usePermissions } from "@/hooks/use-permissions";

const PAGE_SIZE = 12;
const numberFormat = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });

function money(value: string | null) {
  if (value === null || value === "") return "—";
  return numberFormat.format(Number(value));
}

function isLowStock(product: Product) {
  if (product.stock_min === null) return false;
  return Number(product.stock_quantity ?? 0) <= Number(product.stock_min);
}

function flatten(nodes: Category[], depth = 0): { id: number; label: string }[] {
  return nodes.flatMap((node) => [
    { id: node.id, label: `${"— ".repeat(depth)}${node.name}` },
    ...flatten(node.children, depth + 1),
  ]);
}

function ProductThumb({ product, className }: { product: Product; className?: string }) {
  const src = apiUrl(product.image_thumbnail_url);
  if (src) {
    return <img src={src} alt={product.name} className={className} loading="lazy" />;
  }
  return (
    <div className={`flex items-center justify-center bg-muted text-muted-foreground ${className ?? ""}`}>
      <ImageOff className="h-6 w-6" aria-hidden />
    </div>
  );
}

export function ProductsPage() {
  const queryClient = useQueryClient();
  const { can } = usePermissions();

  const [view, setView] = useState<"cards" | "table">("cards");
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [scanValue, setScanValue] = useState("");
  const [categoryId, setCategoryId] = useState<number | null>(null);
  const [activeFilter, setActiveFilter] = useState<"all" | "active" | "inactive">("all");
  const [lowStock, setLowStock] = useState(false);
  const [page, setPage] = useState(1);
  const [sorting, setSorting] = useState<SortingState>([{ id: "name", desc: false }]);
  const [selected, setSelected] = useState<Record<number, boolean>>({});
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Product | null>(null);
  const [labelsOpen, setLabelsOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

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
    category_id: categoryId,
    is_active: activeFilter === "all" ? undefined : activeFilter === "active",
    low_stock: lowStock || undefined,
    sort,
    order,
  };

  const productsQuery = useQuery({
    queryKey: ["products", filters],
    queryFn: () => api.products.list(filters),
  });

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: () => api.categories.list(true, false),
  });

  const categoryOptions = useMemo(() => flatten(categoriesQuery.data ?? []), [categoriesQuery.data]);
  const categoryNames = useMemo(
    () => new Map(categoryOptions.map((option) => [option.id, option.label.replace(/^—\s*/, "")])),
    [categoryOptions]
  );

  const items = productsQuery.data?.items ?? [];
  const total = productsQuery.data?.total ?? 0;
  const pages = productsQuery.data?.pages ?? 0;
  const selectedProducts = items.filter((product) => selected[product.id]);

  const remove = useMutation({
    mutationFn: (id: number) => api.products.remove(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["products"] }),
    onError: (err) => setError(err instanceof ApiError ? err.message : "Suppression impossible"),
  });

  const scan = useMutation({
    mutationFn: (code: string) => api.products.scan(code),
    onSuccess: (product) => {
      setError(null);
      setInfo(null);
      setEditing(product);
      setFormOpen(true);
      setScanValue("");
    },
    onError: () => {
      setInfo(null);
      setError("Aucun article ne correspond à ce code-barres.");
    },
  });

  const openCreate = () => {
    setEditing(null);
    setFormOpen(true);
  };

  const openEdit = (product: Product) => {
    setEditing(product);
    setFormOpen(true);
  };

  const labelItems: LabelTarget[] = selectedProducts.map((product) => ({ product, quantity: 1 }));

  const columns = useMemo<ColumnDef<Product, unknown>[]>(
    () => [
      {
        id: "image",
        header: "",
        enableSorting: false,
        cell: ({ row }) => <ProductThumb product={row.original} className="h-9 w-9 rounded-md object-cover" />,
      },
      {
        id: "code",
        accessorKey: "code",
        header: "SKU",
        enableSorting: true,
        cell: ({ row }) => <span className="font-mono text-xs">{row.original.code}</span>,
      },
      {
        id: "name",
        accessorKey: "name",
        header: "Désignation",
        enableSorting: true,
        cell: ({ row }) => <span className="font-medium">{row.original.name}</span>,
      },
      {
        id: "category",
        header: "Catégorie",
        enableSorting: false,
        cell: ({ row }) => (
          <span className="text-xs text-muted-foreground">
            {row.original.category_id ? categoryNames.get(row.original.category_id) ?? "—" : "—"}
          </span>
        ),
      },
      {
        id: "barcode",
        accessorKey: "barcode",
        header: "Code-barres",
        enableSorting: false,
        cell: ({ row }) => <span className="font-mono text-xs">{row.original.barcode ?? "—"}</span>,
      },
      {
        id: "sale_price",
        accessorKey: "sale_price",
        header: "Prix",
        enableSorting: true,
        cell: ({ row }) => <span className="tabular-nums">{money(row.original.sale_price)}</span>,
      },
      {
        id: "stock_quantity",
        accessorKey: "stock_quantity",
        header: "Stock",
        enableSorting: false,
        cell: ({ row }) => (
          <span className={isLowStock(row.original) ? "font-semibold text-destructive" : "tabular-nums"}>
            {money(row.original.stock_quantity)}
          </span>
        ),
      },
      {
        id: "is_active",
        accessorKey: "is_active",
        header: "Statut",
        enableSorting: true,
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
            {can("products:update") && (
              <Button variant="ghost" size="icon" aria-label={`Modifier ${row.original.name}`} onClick={() => openEdit(row.original)}>
                <Pencil className="h-4 w-4" />
              </Button>
            )}
            {can("products:delete") && (
              <Button
                variant="ghost"
                size="icon"
                className="text-destructive"
                aria-label={`Supprimer ${row.original.name}`}
                onClick={() => {
                  if (window.confirm(`Supprimer ${row.original.name} ?`)) remove.mutate(row.original.id);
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
    [can, categoryNames]
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Articles</h1>
          <p className="text-sm text-muted-foreground">
            {total} article(s) — codes-barres EAN-13, images, étiquettes et import en masse.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex overflow-hidden rounded-lg border">
            <Button
              variant={view === "cards" ? "secondary" : "ghost"}
              size="sm"
              className="rounded-none"
              onClick={() => setView("cards")}
              aria-label="Vue cartes"
            >
              <Grid2x2 className="h-4 w-4" />
            </Button>
            <Button
              variant={view === "table" ? "secondary" : "ghost"}
              size="sm"
              className="rounded-none"
              onClick={() => setView("table")}
              aria-label="Vue tableau"
            >
              <List className="h-4 w-4" />
            </Button>
          </div>
          <Button variant="outline" onClick={() => setImportOpen(true)}>
            <Download className="h-4 w-4" /> Import / export
          </Button>
          {can("products:create") && (
            <Button onClick={openCreate}>
              <Plus className="h-4 w-4" /> Nouvel article
            </Button>
          )}
        </div>
      </div>

      <div className="flex flex-col gap-2 lg:flex-row lg:items-center">
        {/* Recherche « scan » : lecteur USB (HID) qui valide avec Entrée. */}
        <form
          className="relative flex-1"
          onSubmit={(event) => {
            event.preventDefault();
            if (scanValue.trim()) scan.mutate(scanValue.trim());
          }}
        >
          <ScanLine className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-primary" />
          <Input
            value={scanValue}
            onChange={(event) => setScanValue(event.target.value)}
            placeholder="Scanner un code-barres (Entrée pour valider)…"
            aria-label="Recherche par code-barres"
            className="pl-9"
          />
        </form>
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Rechercher (SKU, nom, code-barres)…"
            className="pl-9"
            aria-label="Recherche"
          />
        </div>
        <select
          className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          value={categoryId ?? ""}
          onChange={(event) => {
            setCategoryId(event.target.value ? Number(event.target.value) : null);
            setPage(1);
          }}
          aria-label="Filtrer par catégorie"
        >
          <option value="">Toutes les catégories</option>
          {categoryOptions.map((option) => (
            <option key={option.id} value={option.id}>
              {option.label}
            </option>
          ))}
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
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          <Checkbox
            checked={lowStock}
            onCheckedChange={(checked) => {
              setLowStock(checked === true);
              setPage(1);
            }}
          />
          Stock bas
        </label>
      </div>

      {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}
      {info && <p className="rounded-lg bg-primary/10 px-3 py-2 text-sm text-primary">{info}</p>}

      {selectedProducts.length > 0 && (
        <div className="flex items-center justify-between rounded-lg border bg-muted/40 px-3 py-2 text-sm">
          <span>{selectedProducts.length} article(s) sélectionné(s)</span>
          <Button size="sm" onClick={() => setLabelsOpen(true)}>
            <Printer className="h-4 w-4" /> Imprimer les étiquettes
          </Button>
        </div>
      )}

      {view === "table" ? (
        <DataTable
          columns={columns}
          data={items}
          total={total}
          page={productsQuery.data?.page ?? page}
          pageSize={PAGE_SIZE}
          pages={pages}
          isLoading={productsQuery.isLoading}
          sorting={sorting}
          onSortingChange={(next) => {
            setSorting(next);
            setPage(1);
          }}
          onPageChange={setPage}
          emptyMessage="Aucun article trouvé"
        />
      ) : productsQuery.isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {Array.from({ length: 8 }).map((_, index) => (
            <Skeleton key={index} className="h-56 w-full rounded-xl" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <p className="rounded-xl border px-4 py-12 text-center text-sm text-muted-foreground">Aucun article trouvé.</p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {items.map((product) => (
            <article key={product.id} className="group overflow-hidden rounded-xl border bg-background shadow-sm">
              <div className="relative">
                <ProductThumb product={product} className="h-36 w-full object-cover" />
                <div className="absolute left-2 top-2 rounded-md bg-background/90 p-1 shadow">
                  <Checkbox
                    checked={Boolean(selected[product.id])}
                    onCheckedChange={(checked) =>
                      setSelected((current) => ({ ...current, [product.id]: checked === true }))
                    }
                    aria-label={`Sélectionner ${product.name}`}
                  />
                </div>
                <div className="absolute right-2 top-2">
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button variant="secondary" size="icon" className="h-7 w-7" aria-label="Actions article">
                        <MoreHorizontal className="h-4 w-4" />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end">
                      {can("products:update") && (
                        <DropdownMenuItem onClick={() => openEdit(product)}>
                          <Pencil className="h-4 w-4" /> Modifier
                        </DropdownMenuItem>
                      )}
                      {can("products:delete") && (
                        <DropdownMenuItem
                          className="text-destructive focus:text-destructive"
                          onClick={() => {
                            if (window.confirm(`Supprimer ${product.name} ?`)) remove.mutate(product.id);
                          }}
                        >
                          <Trash2 className="h-4 w-4" /> Supprimer
                        </DropdownMenuItem>
                      )}
                    </DropdownMenuContent>
                  </DropdownMenu>
                </div>
              </div>
              <div className="space-y-1 p-3">
                <div className="flex items-start justify-between gap-2">
                  <p className="line-clamp-2 text-sm font-medium">{product.name}</p>
                  {!product.is_active && <Badge variant="outline">Inactif</Badge>}
                </div>
                <p className="font-mono text-xs text-muted-foreground">{product.code}</p>
                <p className="font-mono text-[11px] text-muted-foreground">{product.barcode ?? "sans code-barres"}</p>
                <div className="flex items-center justify-between pt-1">
                  <span className="text-sm font-semibold tabular-nums">{money(product.sale_price)}</span>
                  <span className={`text-xs ${isLowStock(product) ? "font-semibold text-destructive" : "text-muted-foreground"}`}>
                    stock {money(product.stock_quantity)}
                  </span>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      {view === "cards" && pages > 1 && (
        <div className="flex items-center justify-between text-sm text-muted-foreground">
          <span>
            {total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, total)} sur {total}
          </span>
          <div className="flex items-center gap-2">
            <span>
              Page {page} / {pages}
            </span>
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Précédent
            </Button>
            <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>
              Suivant
            </Button>
          </div>
        </div>
      )}

      <ProductFormDialog
        product={editing}
        open={formOpen}
        categories={categoriesQuery.data ?? []}
        onOpenChange={setFormOpen}
      />

      <LabelsDialog open={labelsOpen} onOpenChange={setLabelsOpen} items={labelItems} />

      <ImportExportDialog open={importOpen} onOpenChange={setImportOpen} filters={filters} />
    </div>
  );
}
