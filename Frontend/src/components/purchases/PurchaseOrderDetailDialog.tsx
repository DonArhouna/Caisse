import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, CheckCircle2, FileDown, Pencil, Send, Truck } from "lucide-react";

import { api, ApiError } from "@/api/client";
import type { PurchaseOrder } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useMoney } from "@/hooks/use-money";
import { usePermissions } from "@/hooks/use-permissions";

export const ORDER_STATUS: Record<string, string> = {
  draft: "Brouillon",
  sent: "Envoyé",
  partially_received: "Partiellement reçu",
  received: "Reçu",
  cancelled: "Annulé",
};

export function statusVariant(status: string): "default" | "secondary" | "outline" | "destructive" {
  if (status === "received") return "default";
  if (status === "partially_received") return "secondary";
  if (status === "cancelled") return "destructive";
  return "outline";
}

function formatDate(value: string | null | undefined) {
  return value ? new Date(value).toLocaleDateString("fr-FR") : "—";
}

export function PurchaseOrderDetailDialog({
  orderId,
  open,
  onOpenChange,
  onEdit,
  onReceive,
}: {
  orderId: number | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onEdit: (order: PurchaseOrder) => void;
  onReceive: (order: PurchaseOrder) => void;
}) {
  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const { formatMoney, formatQuantity } = useMoney();
  const [error, setError] = useState<string | null>(null);

  const orderQuery = useQuery({
    queryKey: ["purchase-order", orderId],
    queryFn: () => api.purchasing.order(orderId as number),
    enabled: open && orderId !== null,
  });
  const order = orderQuery.data;

  const transition = useMutation({
    mutationFn: ({ id, status, reason }: { id: number; status: string; reason?: string | null }) =>
      api.purchasing.transition(id, status, reason),
    onSuccess: () => {
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ["purchase-orders"] });
      void queryClient.invalidateQueries({ queryKey: ["purchase-order", orderId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Action impossible"),
  });

  const canUpdate = can("purchases:update");
  const canReceive = can(["purchases:create", "stock:validate"]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            Bon de commande {order?.code ?? ""}
            {order && <Badge variant={statusVariant(order.status)}>{ORDER_STATUS[order.status] ?? order.status}</Badge>}
          </DialogTitle>
          <DialogDescription>
            {order?.supplier_name ?? "Fournisseur"} — commandé le {formatDate(order?.ordered_at)}
          </DialogDescription>
        </DialogHeader>

        {orderQuery.isLoading || !order ? (
          <Skeleton className="h-48 w-full" />
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2">
              {order.status === "draft" && canUpdate && (
                <Button type="button" variant="outline" onClick={() => onEdit(order)}>
                  <Pencil className="h-4 w-4" /> Modifier
                </Button>
              )}
              {order.status === "draft" && canUpdate && (
                <Button
                  type="button"
                  onClick={() => transition.mutate({ id: order.id, status: "sent" })}
                  disabled={transition.isPending}
                >
                  <Send className="h-4 w-4" /> Envoyer
                </Button>
              )}
              {(order.status === "sent" || order.status === "partially_received") && canReceive && (
                <Button type="button" onClick={() => onReceive(order)}>
                  <Truck className="h-4 w-4" /> Réceptionner
                </Button>
              )}
              {(order.status === "draft" || order.status === "sent") && canUpdate && (
                <Button
                  type="button"
                  variant="outline"
                  className="text-destructive"
                  disabled={transition.isPending}
                  onClick={() => {
                    if (window.confirm(`Annuler le bon de commande ${order.code} ?`)) {
                      transition.mutate({ id: order.id, status: "cancelled" });
                    }
                  }}
                >
                  <Ban className="h-4 w-4" /> Annuler le bon
                </Button>
              )}
              <Button
                type="button"
                variant="outline"
                onClick={() => void api.purchasing.pdf(order.id, order.code)}
              >
                <FileDown className="h-4 w-4" /> Exporter en PDF
              </Button>
              {order.status === "received" && (
                <span className="flex items-center gap-1 text-sm text-muted-foreground">
                  <CheckCircle2 className="h-4 w-4" /> Entièrement reçu
                </span>
              )}
            </div>

            <div className="rounded-xl border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Article</TableHead>
                    <TableHead className="text-right">Qté</TableHead>
                    <TableHead className="text-right">Reçu</TableHead>
                    <TableHead className="text-right">Restant</TableHead>
                    <TableHead className="text-right">Prix unit.</TableHead>
                    <TableHead className="text-right">TVA</TableHead>
                    <TableHead className="text-right">Total HT</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {order.lines.map((line) => (
                    <TableRow key={line.id}>
                      <TableCell>
                        <span className="font-medium">{line.description ?? line.product_code}</span>{" "}
                        <span className="font-mono text-xs text-muted-foreground">{line.product_code}</span>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{formatQuantity(line.quantity)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatQuantity(line.quantity_received)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatQuantity(line.remaining)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(line.unit_price)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatQuantity(line.tax_rate)} %</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(line.line_total)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>

            <div className="flex justify-end gap-6 rounded-lg bg-muted/40 px-4 py-2 text-sm">
              <span>
                Sous-total HT : <strong className="tabular-nums">{formatMoney(order.subtotal)}</strong>
              </span>
              <span>
                TVA : <strong className="tabular-nums">{formatMoney(order.total_tax)}</strong>
              </span>
              <span>
                Total TTC : <strong className="tabular-nums">{formatMoney(order.total_amount)}</strong>
              </span>
            </div>

            {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
