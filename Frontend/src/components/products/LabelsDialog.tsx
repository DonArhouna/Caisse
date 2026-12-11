import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Loader2, Printer } from "lucide-react";

import { api, ApiError } from "@/api/client";
import type { Product } from "@/api/types";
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

export interface LabelTarget {
  product: Product;
  quantity: number;
}

export function LabelsDialog({
  open,
  onOpenChange,
  items,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  items: LabelTarget[];
}) {
  const [quantities, setQuantities] = useState<Record<number, number>>({});
  const [sheet, setSheet] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const formats = useQuery({
    queryKey: ["products", "sheet-formats"],
    queryFn: api.products.sheetFormats,
    enabled: open,
    staleTime: 300_000,
  });

  useEffect(() => {
    if (!open) return;
    setError(null);
    setInfo(null);
    setQuantities(Object.fromEntries(items.map((item) => [item.product.id, item.quantity])));
  }, [open, items]);

  const total = items.reduce((sum, item) => sum + (quantities[item.product.id] ?? 0), 0);

  const generate = async () => {
    setError(null);
    setInfo(null);
    try {
      const result = await api.products.labelsPdf(
        items.map((item) => ({ product_id: item.product.id, quantity: quantities[item.product.id] ?? 1 })),
        sheet || null
      );
      if (result.mode === "async") {
        setInfo(`Génération en arrière-plan lancée (${total} étiquettes, tâche ${result.jobId ?? "arq"}).`);
      } else {
        onOpenChange(false);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Génération impossible");
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Imprimer des étiquettes</DialogTitle>
          <DialogDescription>Nom, prix et code-barres sur une planche configurable.</DialogDescription>
        </DialogHeader>

        {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}
        {info && <p className="rounded-lg bg-primary/10 px-3 py-2 text-sm text-primary">{info}</p>}

        <div className="space-y-3">
          <div className="space-y-2">
            <Label htmlFor="sheet-format">Format de planche</Label>
            <select
              id="sheet-format"
              className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
              value={sheet}
              onChange={(event) => setSheet(event.target.value)}
            >
              <option value="">Format par défaut de la société</option>
              {(formats.data ?? []).map((format) => (
                <option key={format.code} value={format.code}>
                  {format.description}
                </option>
              ))}
            </select>
          </div>

          <div className="max-h-64 space-y-2 overflow-y-auto rounded-lg border p-3">
            {items.map((item) => (
              <div key={item.product.id} className="flex items-center justify-between gap-3 text-sm">
                <div className="min-w-0">
                  <p className="truncate font-medium">{item.product.name}</p>
                  <p className="font-mono text-xs text-muted-foreground">{item.product.barcode ?? item.product.code}</p>
                </div>
                <Input
                  type="number"
                  min={1}
                  max={500}
                  className="h-8 w-20"
                  aria-label={`Quantité pour ${item.product.name}`}
                  value={quantities[item.product.id] ?? 1}
                  onChange={(event) =>
                    setQuantities((current) => ({
                      ...current,
                      [item.product.id]: Math.max(1, Number(event.target.value) || 1),
                    }))
                  }
                />
              </div>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">{total} étiquette(s) au total.</p>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Annuler
          </Button>
          <Button type="button" onClick={generate} disabled={total === 0}>
            {formats.isLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Printer className="h-4 w-4" />}
            Générer le PDF
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
