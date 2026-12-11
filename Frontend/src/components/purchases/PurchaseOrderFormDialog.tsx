import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";

import { api, ApiError } from "@/api/client";
import type { PurchaseOrder, PurchaseOrderInput } from "@/api/types";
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
import { useMoney } from "@/hooks/use-money";
import { usePermissions } from "@/hooks/use-permissions";
import { useWarehouses } from "@/hooks/use-warehouses";
import { computeOrderTotals } from "@/lib/money";

interface LineDraft {
  product_id: string;
  quantity: string;
  unit_price: string;
  tax_rate: string;
}

const EMPTY_LINE: LineDraft = { product_id: "", quantity: "1", unit_price: "0", tax_rate: "0" };

export function PurchaseOrderFormDialog({
  open,
  onOpenChange,
  order,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  order: PurchaseOrder | null;
}) {
  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const { formatMoney } = useMoney();
  const canViewCosts = can("stock:view_costs");
  const warehousesQuery = useWarehouses();

  const [supplierId, setSupplierId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [reference, setReference] = useState("");
  const [expectedAt, setExpectedAt] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<LineDraft[]>([EMPTY_LINE]);
  const [error, setError] = useState<string | null>(null);

  const suppliersQuery = useQuery({
    queryKey: ["suppliers", "options"],
    queryFn: () => api.suppliers.list({ page_size: 200, is_active: true, sort: "name", order: "asc" }),
    enabled: open,
  });

  const productsQuery = useQuery({
    queryKey: ["products", "purchase-options"],
    queryFn: () => api.products.list({ page_size: 100, sort: "name", order: "asc" }),
    enabled: open,
  });

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (order) {
      setSupplierId(String(order.supplier_id));
      setWarehouseId(String(order.warehouse_id));
      setReference(order.reference ?? "");
      setExpectedAt(order.expected_at ? order.expected_at.slice(0, 10) : "");
      setNotes(order.notes ?? "");
      setLines(
        order.lines.map((line) => ({
          product_id: String(line.product_id),
          quantity: String(line.quantity),
          unit_price: line.unit_price === null ? "0" : String(line.unit_price),
          tax_rate: String(line.tax_rate),
        }))
      );
    } else {
      setSupplierId("");
      setWarehouseId("");
      setReference("");
      setExpectedAt("");
      setNotes("");
      setLines([EMPTY_LINE]);
    }
  }, [open, order]);

  useEffect(() => {
    if (!open || warehouseId || !warehousesQuery.data?.length) return;
    setWarehouseId(String(warehousesQuery.data[0].id));
  }, [open, warehouseId, warehousesQuery.data]);

  const totals = useMemo(
    () => computeOrderTotals(lines.map((line) => ({ ...line, unit_price: canViewCosts ? line.unit_price : 0 }))),
    [lines, canViewCosts]
  );

  const save = useMutation({
    mutationFn: (payload: PurchaseOrderInput) =>
      order ? api.purchasing.updateOrder(order.id, payload) : api.purchasing.createOrder(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["purchase-orders"] });
      onOpenChange(false);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Enregistrement impossible"),
  });

  const updateLine = (index: number, patch: Partial<LineDraft>) => {
    setLines((current) => current.map((line, i) => (i === index ? { ...line, ...patch } : line)));
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-4xl">
        <DialogHeader>
          <DialogTitle>{order ? "Modifier le bon de commande" : "Nouveau bon de commande"}</DialogTitle>
          <DialogDescription>Brouillon modifiable jusqu&apos;à l&apos;envoi au fournisseur.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            setError(null);
            if (!supplierId || !warehouseId) {
              setError("Sélectionnez un fournisseur et un dépôt.");
              return;
            }
            if (lines.some((line) => !line.product_id || Number(line.quantity) <= 0)) {
              setError("Chaque ligne doit avoir un article et une quantité positive.");
              return;
            }
            save.mutate({
              supplier_id: Number(supplierId),
              warehouse_id: Number(warehouseId),
              reference: reference || null,
              notes: notes || null,
              expected_at: expectedAt || null,
              lines: lines.map((line) => ({
                product_id: Number(line.product_id),
                quantity: line.quantity,
                unit_price: canViewCosts ? line.unit_price || "0" : "0",
                tax_rate: line.tax_rate || "0",
              })),
            });
          }}
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="po-supplier">Fournisseur</Label>
              <select
                id="po-supplier"
                className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                value={supplierId}
                onChange={(event) => setSupplierId(event.target.value)}
              >
                <option value="">—</option>
                {(suppliersQuery.data?.items ?? []).map((supplier) => (
                  <option key={supplier.id} value={supplier.id}>
                    {supplier.code} — {supplier.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="po-warehouse">Dépôt</Label>
              <select
                id="po-warehouse"
                className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                value={warehouseId}
                onChange={(event) => setWarehouseId(event.target.value)}
              >
                <option value="">—</option>
                {(warehousesQuery.data ?? []).map((warehouse) => (
                  <option key={warehouse.id} value={warehouse.id}>
                    {warehouse.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="po-reference">Référence</Label>
              <Input id="po-reference" value={reference} onChange={(event) => setReference(event.target.value)} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="po-expected">Livraison prévue</Label>
              <Input
                id="po-expected"
                type="date"
                value={expectedAt}
                onChange={(event) => setExpectedAt(event.target.value)}
              />
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <Label>Lignes</Label>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setLines((current) => [...current, { ...EMPTY_LINE }])}
              >
                <Plus className="h-4 w-4" /> Ajouter une ligne
              </Button>
            </div>
            <div className="space-y-2">
              {lines.map((line, index) => (
                <div key={index} className="grid items-end gap-2 rounded-lg border p-2 sm:grid-cols-[3fr_1fr_1fr_1fr_auto]">
                  <select
                    aria-label={`Article ligne ${index + 1}`}
                    className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm"
                    value={line.product_id}
                    onChange={(event) => updateLine(index, { product_id: event.target.value })}
                  >
                    <option value="">Article…</option>
                    {(productsQuery.data?.items ?? []).map((product) => (
                      <option key={product.id} value={product.id}>
                        {product.code} — {product.name}
                      </option>
                    ))}
                  </select>
                  <Input
                    aria-label={`Quantité ligne ${index + 1}`}
                    type="number"
                    min={0}
                    step="0.001"
                    value={line.quantity}
                    onChange={(event) => updateLine(index, { quantity: event.target.value })}
                  />
                  {canViewCosts ? (
                    <Input
                      aria-label={`Prix unitaire ligne ${index + 1}`}
                      type="number"
                      min={0}
                      step="0.0001"
                      value={line.unit_price}
                      onChange={(event) => updateLine(index, { unit_price: event.target.value })}
                    />
                  ) : (
                    <span className="flex h-9 items-center justify-center text-sm text-muted-foreground">—</span>
                  )}
                  <Input
                    aria-label={`TVA ligne ${index + 1}`}
                    type="number"
                    min={0}
                    max={100}
                    step="0.01"
                    value={line.tax_rate}
                    onChange={(event) => updateLine(index, { tax_rate: event.target.value })}
                  />
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label={`Retirer la ligne ${index + 1}`}
                    disabled={lines.length === 1}
                    onClick={() => setLines((current) => current.filter((_, i) => i !== index))}
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="po-notes">Notes</Label>
            <Input id="po-notes" value={notes} onChange={(event) => setNotes(event.target.value)} />
          </div>

          <div className="flex justify-end gap-6 rounded-lg bg-muted/40 px-4 py-2 text-sm">
            <span>
              Sous-total HT : <strong className="tabular-nums">{formatMoney(canViewCosts ? totals.subtotal : null)}</strong>
            </span>
            <span>
              TVA : <strong className="tabular-nums">{formatMoney(canViewCosts ? totals.totalTax : null)}</strong>
            </span>
            <span>
              Total TTC : <strong className="tabular-nums">{formatMoney(canViewCosts ? totals.total : null)}</strong>
            </span>
          </div>

          {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Annuler
            </Button>
            <Button type="submit" disabled={save.isPending}>
              Enregistrer
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
