import { useEffect, useMemo, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ImagePlus, Loader2, Printer, RefreshCw, Trash2 } from "lucide-react";
import { z } from "zod";

import { api, ApiError, apiUrl } from "@/api/client";
import type { Category, Product, ProductInput } from "@/api/types";
import { LabelsDialog } from "@/components/products/LabelsDialog";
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

const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

const decimal = z
  .string()
  .regex(/^\d*([.,]\d{0,3})?$/, "Montant invalide")
  .optional();

const schema = z.object({
  code: z.string().min(1, "SKU requis").max(30),
  name: z.string().min(1, "Désignation requise").max(200),
  description: z.string().max(2000).optional(),
  category_id: z.string().optional(),
  unit_of_measure: z.string().min(1).max(20),
  purchase_price: decimal,
  sale_price: decimal,
  barcode: z.string().max(50).optional(),
  stock_min: decimal,
  stock_max: decimal,
  tracks_expiry: z.boolean(),
  expiry_date: z.string().optional(),
  is_active: z.boolean(),
  is_sold_by_unit: z.boolean(),
  notes: z.string().max(1000).optional(),
});

type FormValues = z.infer<typeof schema>;

const EMPTY: FormValues = {
  code: "",
  name: "",
  description: "",
  category_id: "",
  unit_of_measure: "piece",
  purchase_price: "",
  sale_price: "",
  barcode: "",
  stock_min: "",
  stock_max: "",
  tracks_expiry: false,
  expiry_date: "",
  is_active: true,
  is_sold_by_unit: true,
  notes: "",
};

const UNITS = ["piece", "kg", "g", "L", "cl", "m", "carton", "sac"];

function toPayload(values: FormValues, product: Product | null): ProductInput {
  const number = (value?: string) => (value && value.trim() !== "" ? value.replace(",", ".") : null);
  const payload: ProductInput = {
    code: values.code.trim(),
    name: values.name.trim(),
    description: values.description?.trim() || null,
    category_id: values.category_id ? Number(values.category_id) : null,
    unit_of_measure: values.unit_of_measure,
    purchase_price: number(values.purchase_price),
    sale_price: number(values.sale_price),
    sale_price_incl_tax: false,
    stock_min: number(values.stock_min),
    stock_max: number(values.stock_max),
    stock_reorder: null,
    tracks_expiry: values.tracks_expiry,
    expiry_date: values.tracks_expiry ? values.expiry_date || null : null,
    shelf_life_days: null,
    is_active: values.is_active,
    is_sold_by_unit: values.is_sold_by_unit,
    notes: values.notes?.trim() || null,
  };
  const barcode = values.barcode?.trim();
  if (barcode) {
    payload.barcode = barcode;
  } else if (!product) {
    // Création avec champ vide : le serveur génère un EAN-13 interne.
    payload.barcode = undefined;
  }
  // En édition, un champ vide laisse le code-barres existant intact.
  return payload;
}

function flatten(nodes: Category[]): { id: number; label: string }[] {
  const walk = (items: Category[], depth: number): { id: number; label: string }[] =>
    items.flatMap((item) => [
      { id: item.id, label: `${"— ".repeat(depth)}${item.name}` },
      ...walk(item.children, depth + 1),
    ]);
  return walk(nodes, 0);
}

export function ProductFormDialog({
  product,
  open,
  categories,
  onOpenChange,
}: {
  product: Product | null;
  open: boolean;
  categories: Category[];
  onOpenChange: (open: boolean) => void;
}) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [labelsOpen, setLabelsOpen] = useState(false);
  const [assets, setAssets] = useState<{ barcode?: string; qr?: string }>({});
  const fileInput = useRef<HTMLInputElement>(null);

  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });
  const categoryOptions = useMemo(() => flatten(categories), [categories]);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setImageFile(null);
    setPreviewUrl(null);
    if (product) {
      form.reset({
        code: product.code,
        name: product.name,
        description: product.description ?? "",
        category_id: product.category_id ? String(product.category_id) : "",
        unit_of_measure: product.unit_of_measure,
        purchase_price: product.purchase_price ?? "",
        sale_price: product.sale_price ?? "",
        barcode: product.barcode ?? "",
        stock_min: product.stock_min ?? "",
        stock_max: product.stock_max ?? "",
        tracks_expiry: product.tracks_expiry,
        expiry_date: product.expiry_date ?? "",
        is_active: product.is_active,
        is_sold_by_unit: product.is_sold_by_unit,
        notes: product.notes ?? "",
      });
    } else {
      form.reset(EMPTY);
    }
  }, [open, product, form]);

  // Les endpoints code-barres/QR exigent le jeton : on les charge en blob authentifié.
  useEffect(() => {
    if (!open || !product) {
      setAssets({});
      return;
    }
    let cancelled = false;
    void (async () => {
      const [barcode, qr] = await Promise.all([
        api.products.assetUrl(`/products/${product.id}/barcode.png`).catch(() => undefined),
        api.products.assetUrl(`/products/${product.id}/qrcode.png`).catch(() => undefined),
      ]);
      if (!cancelled) setAssets({ barcode, qr });
    })();
    return () => {
      cancelled = true;
    };
  }, [open, product]);

  const pickFile = (file: File) => {
    if (!ALLOWED_TYPES.includes(file.type)) {
      setError("Format non supporté : JPEG, PNG ou WebP attendu");
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setError("Image trop volumineuse (10 Mo maximum)");
      return;
    }
    setError(null);
    setImageFile(file);
    setPreviewUrl(URL.createObjectURL(file));
  };

  const save = useMutation({
    mutationFn: async (values: FormValues) => {
      const payload = toPayload(values, product);
      const saved = product ? await api.products.update(product.id, payload) : await api.products.create(payload);
      if (imageFile) await api.products.uploadImage(saved.id, imageFile);
      return saved;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["products"] });
      onOpenChange(false);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Enregistrement impossible"),
  });

  const regenerate = useMutation({
    mutationFn: (id: number) => api.products.generateBarcode(id),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["products"] });
      form.setValue("barcode", updated.barcode ?? "");
      if (updated.id) {
        void api.products
          .assetUrl(`/products/${updated.id}/barcode.png`)
          .then((url) => setAssets((current) => ({ ...current, barcode: url })))
          .catch(() => undefined);
      }
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Génération impossible"),
  });

  const removeImage = useMutation({
    mutationFn: (id: number) => api.products.removeImage(id),
    onSuccess: () => {
      setImageFile(null);
      setPreviewUrl(null);
      queryClient.invalidateQueries({ queryKey: ["products"] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Suppression impossible"),
  });

  const thumbnail = previewUrl ?? apiUrl(product?.image_thumbnail_url ?? product?.image_url ?? null);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{product ? `Modifier ${product.name}` : "Nouvel article"}</DialogTitle>
          <DialogDescription>
            Le code-barres vide est généré automatiquement (EAN-13 interne à la société).
          </DialogDescription>
        </DialogHeader>

        {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

        <form className="space-y-5" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
          <div className="grid gap-5 sm:grid-cols-[220px_1fr]">
            {/* ── Image : drag & drop, prévisualisation, suppression ── */}
            <div className="space-y-2">
              <Label>Image</Label>
              <div
                role="button"
                tabIndex={0}
                onClick={() => fileInput.current?.click()}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") fileInput.current?.click();
                }}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(event) => {
                  event.preventDefault();
                  setDragging(false);
                  const file = event.dataTransfer.files?.[0];
                  if (file) pickFile(file);
                }}
                className={`flex h-40 cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed p-2 text-center text-xs text-muted-foreground transition-colors ${
                  dragging ? "border-primary bg-primary/5" : "border-input"
                }`}
              >
                {thumbnail ? (
                  <img src={thumbnail} alt="Aperçu de l'article" className="h-full w-full rounded-lg object-contain" />
                ) : (
                  <>
                    <ImagePlus className="h-6 w-6" />
                    <span>Glissez une image ou cliquez</span>
                    <span>JPEG / PNG / WebP, 10 Mo max</span>
                  </>
                )}
              </div>
              <input
                ref={fileInput}
                type="file"
                accept={ALLOWED_TYPES.join(",")}
                className="hidden"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file) pickFile(file);
                  event.target.value = "";
                }}
              />
              {product && (product.image_url || imageFile) && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="w-full"
                  onClick={() => removeImage.mutate(product.id)}
                >
                  <Trash2 className="h-3.5 w-3.5" /> Retirer l&apos;image
                </Button>
              )}
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="product-code">SKU</Label>
                <Input id="product-code" {...form.register("code")} placeholder="ART-0001" />
                {form.formState.errors.code && (
                  <p className="text-xs text-destructive">{form.formState.errors.code.message}</p>
                )}
              </div>
              <div className="space-y-2">
                <Label htmlFor="product-name">Désignation</Label>
                <Input id="product-name" {...form.register("name")} />
                {form.formState.errors.name && (
                  <p className="text-xs text-destructive">{form.formState.errors.name.message}</p>
                )}
              </div>
              <div className="space-y-2">
                <Label htmlFor="product-category">Catégorie</Label>
                <select
                  id="product-category"
                  className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                  {...form.register("category_id")}
                >
                  <option value="">Aucune</option>
                  {categoryOptions.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="product-unit">Unité</Label>
                <select
                  id="product-unit"
                  className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                  {...form.register("unit_of_measure")}
                >
                  {UNITS.map((unit) => (
                    <option key={unit} value={unit}>
                      {unit}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="product-purchase">Prix d&apos;achat</Label>
                <Input id="product-purchase" inputMode="decimal" {...form.register("purchase_price")} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="product-sale">Prix de vente</Label>
                <Input id="product-sale" inputMode="decimal" {...form.register("sale_price")} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="product-barcode">Code-barres</Label>
                <Input
                  id="product-barcode"
                  {...form.register("barcode")}
                  placeholder={product ? product.barcode ?? "" : "auto (EAN-13)"}
                />
                {form.formState.errors.barcode && (
                  <p className="text-xs text-destructive">{form.formState.errors.barcode.message}</p>
                )}
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="space-y-2">
                  <Label htmlFor="product-min">Stock min</Label>
                  <Input id="product-min" inputMode="decimal" {...form.register("stock_min")} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="product-max">Stock max</Label>
                  <Input id="product-max" inputMode="decimal" {...form.register("stock_max")} />
                </div>
              </div>
              <div className="space-y-2 sm:col-span-2">
                <Label htmlFor="product-notes">Notes</Label>
                <Input id="product-notes" {...form.register("notes")} />
              </div>
            </div>
          </div>

          <div className="flex flex-wrap gap-5 text-sm">
            <label className="flex items-center gap-2">
              <Checkbox
                checked={form.watch("is_active")}
                onCheckedChange={(checked) => form.setValue("is_active", checked === true)}
              />
              Article actif
            </label>
            <label className="flex items-center gap-2">
              <Checkbox
                checked={form.watch("is_sold_by_unit")}
                onCheckedChange={(checked) => form.setValue("is_sold_by_unit", checked === true)}
              />
              Vendu à l&apos;unité
            </label>
            <label className="flex items-center gap-2">
              <Checkbox
                checked={form.watch("tracks_expiry")}
                onCheckedChange={(checked) => form.setValue("tracks_expiry", checked === true)}
              />
              Suivi de péremption
            </label>
            {form.watch("tracks_expiry") && (
              <Input type="date" className="h-8 w-40" aria-label="Date de péremption" {...form.register("expiry_date")} />
            )}
          </div>

          {product && (
            <div className="space-y-2 rounded-xl border p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-medium">Code-barres & QR</p>
                <div className="flex gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={regenerate.isPending}
                    onClick={() => regenerate.mutate(product.id)}
                  >
                    <RefreshCw className="h-3.5 w-3.5" /> Regénérer
                  </Button>
                  <Button type="button" size="sm" variant="outline" onClick={() => setLabelsOpen(true)}>
                    <Printer className="h-3.5 w-3.5" /> Étiquettes
                  </Button>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-4">
                {assets.barcode ? (
                  <img src={assets.barcode} alt={`Code-barres ${product.barcode ?? product.code}`} className="h-16" />
                ) : (
                  <span className="text-xs text-muted-foreground">Code-barres indisponible</span>
                )}
                {assets.qr ? <img src={assets.qr} alt="QR code de l'article" className="h-16 w-16" /> : null}
                <span className="font-mono text-xs text-muted-foreground">{product.barcode ?? "—"}</span>
              </div>
            </div>
          )}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Annuler
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
              Enregistrer
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>

      {product && (
        <LabelsDialog
          open={labelsOpen}
          onOpenChange={setLabelsOpen}
          items={[{ product, quantity: 1 }]}
        />
      )}
    </Dialog>
  );
}
