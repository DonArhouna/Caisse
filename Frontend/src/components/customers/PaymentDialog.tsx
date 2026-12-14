import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "@/api/client";
import type { CustomerInvoiceRow } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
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
import { toNumber } from "@/lib/money";

interface PaymentDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  customerId: number;
  customerName: string;
  invoices: CustomerInvoiceRow[];
}

export function PaymentDialog({ open, onOpenChange, customerId, customerName, invoices }: PaymentDialogProps) {
  const queryClient = useQueryClient();
  const { formatMoney } = useMoney();
  const [amount, setAmount] = useState("");
  const [reference, setReference] = useState("");
  const [notes, setNotes] = useState("");
  const [isDeposit, setIsDeposit] = useState(false);
  const [allocations, setAllocations] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setAmount("");
    setReference("");
    setNotes("");
    setIsDeposit(false);
    setAllocations({});
    setError(null);
  }, [open]);

  const openInvoices = useMemo(
    () => invoices.filter((invoice) => (toNumber(invoice.remaining_amount) ?? 0) > 0),
    [invoices]
  );

  const allocatedTotal = useMemo(
    () =>
      openInvoices.reduce((total, invoice) => total + (toNumber(allocations[invoice.id]) ?? 0), 0),
    [allocations, openInvoices]
  );

  const pay = useMutation({
    mutationFn: () =>
      api.customers.pay(customerId, {
        amount,
        reference: reference || null,
        notes: notes || null,
        is_deposit: isDeposit,
        allocations: openInvoices
          .filter((invoice) => (toNumber(allocations[invoice.id]) ?? 0) > 0)
          .map((invoice) => ({ invoice_id: invoice.id, amount: allocations[invoice.id] })),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["customer", customerId] });
      void queryClient.invalidateQueries({ queryKey: ["customers"] });
      onOpenChange(false);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Paiement impossible"),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Encaisser un paiement — {customerName}</DialogTitle>
          <DialogDescription>
            Affectez le montant aux factures. Un surplus n&apos;est accepté qu&apos;avec un acompte explicite.
          </DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (!amount || (toNumber(amount) ?? 0) <= 0) {
              setError("Saisissez un montant positif.");
              return;
            }
            setError(null);
            pay.mutate();
          }}
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-2">
              <Label htmlFor="payment-amount">Montant reçu</Label>
              <Input
                id="payment-amount"
                type="number"
                min={0}
                step="0.01"
                value={amount}
                onChange={(event) => setAmount(event.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="payment-reference">Référence</Label>
              <Input id="payment-reference" value={reference} onChange={(event) => setReference(event.target.value)} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="payment-notes">Notes</Label>
              <Input id="payment-notes" value={notes} onChange={(event) => setNotes(event.target.value)} />
            </div>
          </div>

          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Facture</TableHead>
                  <TableHead className="text-right">Restant dû</TableHead>
                  <TableHead className="text-right">Affecter</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {openInvoices.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={3} className="h-16 text-center text-sm text-muted-foreground">
                      Aucune facture ouverte. Cochez « acompte explicite » pour enregistrer un dépôt.
                    </TableCell>
                  </TableRow>
                ) : (
                  openInvoices.map((invoice) => (
                    <TableRow key={invoice.id}>
                      <TableCell className="font-mono text-xs">{invoice.code}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(invoice.remaining_amount)}</TableCell>
                      <TableCell className="text-right">
                        <Input
                          type="number"
                          min={0}
                          step="0.01"
                          className="ml-auto w-28 text-right"
                          aria-label={`Affecter ${invoice.code}`}
                          value={allocations[invoice.id] ?? ""}
                          onChange={(event) =>
                            setAllocations((current) => ({ ...current, [invoice.id]: event.target.value }))
                          }
                        />
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <label className="flex items-center gap-2">
              <Checkbox checked={isDeposit} onCheckedChange={(checked) => setIsDeposit(checked === true)} />
              Acompte explicite (surplus non affecté)
            </label>
            <span className="text-muted-foreground">
              Affecté : <span className="font-medium tabular-nums">{formatMoney(allocatedTotal)}</span>
            </span>
          </div>

          {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Annuler
            </Button>
            <Button type="submit" disabled={pay.isPending}>
              Encaisser
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
