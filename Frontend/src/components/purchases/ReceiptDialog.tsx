import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "@/api/client";
import type { PurchaseOrder } from "@/api/types";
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
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useMoney } from "@/hooks/use-money";
import { useWarehouses } from "@/hooks/use-warehouses";
import { toNumber } from "@/lib/money";

/**
 * Réception partielle ou totale : chaque quantité est limitée au restant dû.
 * Le dépôt proposé est celui du site actif (dépôt du BC par défaut).
 */
export function ReceiptDialog({
  order,
  open,
  onOpenChange,
  onDone,
}: {
  order: PurchaseOrder | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onDone?: () => void;
}) {
  const queryClient = useQueryClient();
  const { formatQuantity } = useMoney();
  const warehousesQuery = useWarehouses();
  const [quantities, setQuantities] = useState<Record<number, string>>({});
  const [warehouseId, setWarehouseId] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !order) return;
    setError(null);
    setWarehouseId(String(order.warehouse_id));
    setQuantities(
      Object.fromEntries(order.lines.map((line) => [line.id, String(Math.max(Number(line.remaining), 0))]))
    );
  }, [open, order]);

  const receive = useMutation({
    mutationFn: async () => {
      if (!order) throw new Error("Aucun bon de commande");
      const lines = Object.entries(quantities)
        .map(([lineId, value]) => ({ purchase_order_line_id: Number(lineId), quantity_received: value }))
        .filter((line) => Number(line.quantity_received) > 0);
      if (lines.length === 0) throw new Error("Saisissez au moins une quantité reçue.");
      for (const line of lines) {
        const source = order.lines.find((item) => item.id === line.purchase_order_line_id);
        const remaining = toNumber(source?.remaining) ?? 0;
        if (Number(line.quantity_received) > remaining) {
          throw new Error(`Quantité reçue supérieure au restant dû (${formatQuantity(remaining)}).`);
        }
      }
      const receipt = await api.purchasing.createReceipt(order.id, {
        lines,
        warehouse_id: warehouseId ? Number(warehouseId) : null,
      });
      return api.purchasing.validateReceipt(receipt.id);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["purchase-orders"] });
      void queryClient.invalidateQueries({ queryKey: ["receipts"] });
      void queryClient.invalidateQueries({ queryKey: ["stock"] });
      onDone?.();
      onOpenChange(false);
    },
    onError: (err) => setError(err instanceof ApiError || err instanceof Error ? err.message : "Réception impossible"),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>Réceptionner {order?.code ?? ""}</DialogTitle>
          <DialogDescription>
            Les quantités reçues mettent à jour le stock et le statut du bon de commande.
          </DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            setError(null);
            receive.mutate();
          }}
        >
          <div className="space-y-2">
            <Label htmlFor="receipt-warehouse">Dépôt de réception</Label>
            <select
              id="receipt-warehouse"
              className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
              value={warehouseId}
              onChange={(event) => setWarehouseId(event.target.value)}
            >
              {(warehousesQuery.data ?? []).map((warehouse) => (
                <option key={warehouse.id} value={warehouse.id}>
                  {warehouse.name}
                </option>
              ))}
            </select>
          </div>

          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Article</TableHead>
                  <TableHead className="text-right">Commandé</TableHead>
                  <TableHead className="text-right">Déjà reçu</TableHead>
                  <TableHead className="text-right">Restant</TableHead>
                  <TableHead className="text-right">Reçu</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(order?.lines ?? []).map((line) => (
                  <TableRow key={line.id}>
                    <TableCell>
                      <span className="font-mono text-xs">{line.product_code}</span>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{formatQuantity(line.quantity)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatQuantity(line.quantity_received)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatQuantity(line.remaining)}</TableCell>
                    <TableCell className="text-right">
                      <Input
                        aria-label={`Reçu ${line.product_code}`}
                        className="ml-auto h-8 w-24 text-right"
                        type="number"
                        min={0}
                        max={Number(line.remaining)}
                        step="0.001"
                        value={quantities[line.id] ?? ""}
                        onChange={(event) => setQuantities((current) => ({ ...current, [line.id]: event.target.value }))}
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>

          {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Annuler
            </Button>
            <Button type="submit" disabled={receive.isPending}>
              Valider la réception
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
