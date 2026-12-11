import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "@/api/client";
import type { Warehouse } from "@/api/types";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

interface AdjustmentDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  warehouses: Warehouse[];
  defaultWarehouseId: number | null;
  product: { id: number; code: string; name: string } | null;
}

/**
 * Ajustement manuel : quantité **signée** (+ entrée, − sortie) et motif
 * obligatoire. Le motif est enregistré dans `reference` et `notes` du mouvement.
 */
export function AdjustmentDialog({
  open,
  onOpenChange,
  warehouses,
  defaultWarehouseId,
  product,
}: AdjustmentDialogProps) {
  const queryClient = useQueryClient();
  const [productId, setProductId] = useState<number | null>(null);
  const [warehouseId, setWarehouseId] = useState<number | null>(null);
  const [quantity, setQuantity] = useState("");
  const [reason, setReason] = useState("");
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setProductId(product?.id ?? null);
    setWarehouseId(defaultWarehouseId ?? warehouses[0]?.id ?? null);
    setQuantity("");
    setReason("");
    setSearch(product?.code ?? "");
    setError(null);
  }, [open, product, defaultWarehouseId, warehouses]);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedSearch(search), 300);
    return () => clearTimeout(timer);
  }, [search]);

  const productsQuery = useQuery({
    queryKey: ["stock-adjust-products", debouncedSearch],
    queryFn: () => api.products.list({ page_size: 50, search: debouncedSearch || undefined }),
    enabled: open,
  });

  const products = useMemo(() => productsQuery.data?.items ?? [], [productsQuery.data]);

  const mutation = useMutation({
    mutationFn: () =>
      api.stock.adjust({
        product_id: productId as number,
        warehouse_id: warehouseId as number,
        quantity: Number(quantity.replace(",", ".")),
        notes: reason.trim(),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["stock"] });
      onOpenChange(false);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Ajustement refusé"),
  });

  const parsedQuantity = Number(quantity.replace(",", "."));
  const valid =
    productId !== null &&
    warehouseId !== null &&
    Number.isFinite(parsedQuantity) &&
    parsedQuantity !== 0 &&
    reason.trim().length >= 3;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Ajustement de stock</DialogTitle>
          <DialogDescription>
            Quantité signée : positive pour une entrée, négative pour une sortie. Le motif est obligatoire.
          </DialogDescription>
        </DialogHeader>

        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (valid) mutation.mutate();
          }}
        >
          <div className="space-y-1">
            <Label htmlFor="adjust-search">Rechercher un article</Label>
            <Input
              id="adjust-search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="SKU, nom ou code-barres…"
            />
          </div>

          <div className="space-y-1">
            <Label htmlFor="adjust-product">Article</Label>
            <select
              id="adjust-product"
              className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
              value={productId ?? ""}
              onChange={(event) => setProductId(event.target.value ? Number(event.target.value) : null)}
            >
              <option value="">Choisir un article…</option>
              {products.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.code} — {item.name}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1">
            <Label htmlFor="adjust-warehouse">Dépôt</Label>
            <select
              id="adjust-warehouse"
              className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
              value={warehouseId ?? ""}
              onChange={(event) => setWarehouseId(event.target.value ? Number(event.target.value) : null)}
            >
              <option value="">Choisir un dépôt…</option>
              {warehouses.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.code} — {item.name}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1">
            <Label htmlFor="adjust-quantity">Quantité signée</Label>
            <Input
              id="adjust-quantity"
              type="number"
              step="0.001"
              inputMode="decimal"
              value={quantity}
              onChange={(event) => setQuantity(event.target.value)}
              placeholder="ex. 12 ou -3,5"
            />
          </div>

          <div className="space-y-1">
            <Label htmlFor="adjust-reason">Motif</Label>
            <Input
              id="adjust-reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="Casse, écart de comptage, réception oubliée…"
            />
            <p className="text-xs text-muted-foreground">3 caractères minimum.</p>
          </div>

          {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Annuler
            </Button>
            <Button type="submit" disabled={!valid || mutation.isPending}>
              Valider l&apos;ajustement
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
