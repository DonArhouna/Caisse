import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { api, ApiError } from "@/api/client";
import type { SupplierDetail } from "@/api/types";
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

const schema = z.object({
  code: z.string().min(1, "Code requis").max(30),
  name: z.string().min(1, "Nom requis").max(200),
  contact_name: z.string().max(200).optional(),
  email: z.string().email("Email invalide").max(255).or(z.literal("")),
  phone: z.string().max(50).optional(),
  fiscal_id: z.string().max(50).optional(),
  address: z.string().max(1000).optional(),
  city: z.string().max(100).optional(),
  payment_terms: z.string().max(50).optional(),
  payment_terms_days: z.coerce.number().int().min(0).max(365),
  credit_limit: z.coerce.number().min(0),
  notes: z.string().max(1000).optional(),
  is_active: z.boolean(),
});

type FormValues = z.infer<typeof schema>;

const EMPTY: FormValues = {
  code: "",
  name: "",
  contact_name: "",
  email: "",
  phone: "",
  fiscal_id: "",
  address: "",
  city: "",
  payment_terms: "",
  payment_terms_days: 30,
  credit_limit: 0,
  notes: "",
  is_active: true,
};

function toForm(supplier: SupplierDetail): FormValues {
  return {
    code: supplier.code,
    name: supplier.name,
    contact_name: supplier.contact_name ?? "",
    email: supplier.email ?? "",
    phone: supplier.phone ?? "",
    fiscal_id: supplier.fiscal_id ?? "",
    address: supplier.address ?? "",
    city: supplier.city ?? "",
    payment_terms: supplier.payment_terms ?? "",
    payment_terms_days: supplier.payment_terms_days,
    credit_limit: Number(supplier.credit_limit ?? 0),
    notes: supplier.notes ?? "",
    is_active: supplier.is_active,
  };
}

interface SupplierFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  supplier: SupplierDetail | null;
  onCreated?: (supplier: { id: number }) => void;
}

export function SupplierFormDialog({ open, onOpenChange, supplier, onCreated }: SupplierFormDialogProps) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  useEffect(() => {
    if (!open) return;
    setError(null);
    form.reset(supplier ? toForm(supplier) : EMPTY);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, supplier]);

  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const payload = {
        code: values.code,
        name: values.name,
        contact_name: values.contact_name || null,
        email: values.email || null,
        phone: values.phone || null,
        fiscal_id: values.fiscal_id || null,
        address: values.address || null,
        city: values.city || null,
        payment_terms: values.payment_terms || null,
        payment_terms_days: values.payment_terms_days,
        credit_limit: values.credit_limit,
        notes: values.notes || null,
        is_active: values.is_active,
      };
      return supplier ? api.suppliers.update(supplier.id, payload) : api.suppliers.create(payload);
    },
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: ["suppliers"] });
      if (supplier) {
        void queryClient.invalidateQueries({ queryKey: ["supplier", supplier.id] });
      }
      onOpenChange(false);
      onCreated?.(result);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Enregistrement impossible"),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{supplier ? `Modifier ${supplier.name}` : "Nouveau fournisseur"}</DialogTitle>
          <DialogDescription>Le code est unique par société (insensible à la casse).</DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="sup-code">Code</Label>
              <Input id="sup-code" {...form.register("code")} placeholder="FOURN-001" />
              {form.formState.errors.code && (
                <p className="text-xs text-destructive">{form.formState.errors.code.message}</p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="sup-name">Nom</Label>
              <Input id="sup-name" {...form.register("name")} />
              {form.formState.errors.name && (
                <p className="text-xs text-destructive">{form.formState.errors.name.message}</p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="sup-contact">Contact principal</Label>
              <Input id="sup-contact" {...form.register("contact_name")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="sup-email">Email</Label>
              <Input id="sup-email" type="email" {...form.register("email")} />
              {form.formState.errors.email && (
                <p className="text-xs text-destructive">{form.formState.errors.email.message}</p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="sup-phone">Téléphone</Label>
              <Input id="sup-phone" {...form.register("phone")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="sup-fiscal">NIF / identifiant fiscal</Label>
              <Input id="sup-fiscal" {...form.register("fiscal_id")} />
            </div>
            <div className="space-y-2 sm:col-span-2">
              <Label htmlFor="sup-address">Adresse</Label>
              <Input id="sup-address" {...form.register("address")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="sup-city">Ville</Label>
              <Input id="sup-city" {...form.register("city")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="sup-terms">Conditions de paiement</Label>
              <Input id="sup-terms" {...form.register("payment_terms")} placeholder="30 jours fin de mois" />
            </div>
            <div className="space-y-2">
              <Label htmlFor="sup-days">Délai (jours)</Label>
              <Input id="sup-days" type="number" min={0} max={365} {...form.register("payment_terms_days")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="sup-credit">Plafond de crédit</Label>
              <Input id="sup-credit" type="number" min={0} step="0.01" {...form.register("credit_limit")} />
            </div>
            <div className="space-y-2 sm:col-span-2">
              <Label htmlFor="sup-notes">Notes</Label>
              <Input id="sup-notes" {...form.register("notes")} />
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={form.watch("is_active")}
              onCheckedChange={(checked) => form.setValue("is_active", checked === true)}
            />
            Fournisseur actif
          </label>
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
