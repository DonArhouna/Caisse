import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { api, ApiError } from "@/api/client";
import type { Customer, CustomerInput } from "@/api/types";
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
  type: z.enum(["individual", "company", "government"]),
  contact_name: z.string().max(200).optional(),
  email: z.string().email("Email invalide").max(255).or(z.literal("")),
  phone: z.string().max(50).optional(),
  mobile: z.string().max(50).optional(),
  address: z.string().max(1000).optional(),
  city: z.string().max(100).optional(),
  country: z.string().max(100).optional(),
  postal_code: z.string().max(20).optional(),
  fiscal_id: z.string().max(50).optional(),
  rccm: z.string().max(50).optional(),
  payment_terms: z.string().max(50).optional(),
  payment_terms_days: z.string(),
  credit_limit: z.string().optional(),
  notes: z.string().max(1000).optional(),
  is_active: z.boolean(),
});

type FormValues = z.infer<typeof schema>;

const EMPTY: FormValues = {
  code: "",
  name: "",
  type: "individual",
  contact_name: "",
  email: "",
  phone: "",
  mobile: "",
  address: "",
  city: "",
  country: "",
  postal_code: "",
  fiscal_id: "",
  rccm: "",
  payment_terms: "",
  payment_terms_days: "30",
  credit_limit: "",
  notes: "",
  is_active: true,
};

function nullIfEmpty(value: string | undefined): string | null {
  return value && value.trim() !== "" ? value : null;
}

function toPayload(values: FormValues): CustomerInput {
  return {
    code: values.code.trim().toUpperCase(),
    name: values.name.trim(),
    type: values.type,
    contact_name: nullIfEmpty(values.contact_name),
    email: nullIfEmpty(values.email),
    phone: nullIfEmpty(values.phone),
    mobile: nullIfEmpty(values.mobile),
    address: nullIfEmpty(values.address),
    city: nullIfEmpty(values.city),
    country: nullIfEmpty(values.country),
    postal_code: nullIfEmpty(values.postal_code),
    fiscal_id: nullIfEmpty(values.fiscal_id),
    rccm: nullIfEmpty(values.rccm),
    payment_terms: nullIfEmpty(values.payment_terms),
    payment_terms_days: Number(values.payment_terms_days || 0),
    credit_limit: values.credit_limit === "" ? null : values.credit_limit,
    notes: nullIfEmpty(values.notes),
    is_active: values.is_active,
  };
}

interface CustomerFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  customer?: Customer | null;
}

export function CustomerFormDialog({ open, onOpenChange, customer }: CustomerFormDialogProps) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  useEffect(() => {
    if (!open) return;
    setError(null);
    form.reset(
      customer
        ? {
            code: customer.code,
            name: customer.name,
            type: customer.type as FormValues["type"],
            contact_name: customer.contact_name ?? "",
            email: customer.email ?? "",
            phone: customer.phone ?? "",
            mobile: customer.mobile ?? "",
            address: customer.address ?? "",
            city: customer.city ?? "",
            country: customer.country ?? "",
            postal_code: customer.postal_code ?? "",
            fiscal_id: customer.fiscal_id ?? "",
            rccm: customer.rccm ?? "",
            payment_terms: customer.payment_terms ?? "",
            payment_terms_days: String(customer.payment_terms_days),
            credit_limit: customer.credit_limit === null ? "" : String(customer.credit_limit),
            notes: customer.notes ?? "",
            is_active: customer.is_active,
          }
        : EMPTY
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, customer]);

  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const body = toPayload(values);
      return customer ? api.customers.update(customer.id, body) : api.customers.create(body);
    },
    onSuccess: (saved) => {
      void queryClient.invalidateQueries({ queryKey: ["customers"] });
      void queryClient.invalidateQueries({ queryKey: ["customer", saved.id] });
      onOpenChange(false);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Enregistrement impossible"),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>{customer ? "Modifier le client" : "Nouveau client"}</DialogTitle>
          <DialogDescription>
            Le solde d&apos;un client est calculé depuis ses factures et ses paiements.
          </DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
          <div className="grid max-h-[60vh] gap-3 overflow-y-auto pr-1 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="customer-code">Code</Label>
              <Input id="customer-code" {...form.register("code")} />
              {form.formState.errors.code && (
                <p className="text-xs text-destructive">{form.formState.errors.code.message}</p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-name">Nom</Label>
              <Input id="customer-name" {...form.register("name")} />
              {form.formState.errors.name && (
                <p className="text-xs text-destructive">{form.formState.errors.name.message}</p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-type">Type</Label>
              <select
                id="customer-type"
                className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                {...form.register("type")}
              >
                <option value="individual">Particulier</option>
                <option value="company">Entreprise</option>
                <option value="government">Administration</option>
              </select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-contact">Contact</Label>
              <Input id="customer-contact" {...form.register("contact_name")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-email">Email</Label>
              <Input id="customer-email" type="email" {...form.register("email")} />
              {form.formState.errors.email && (
                <p className="text-xs text-destructive">{form.formState.errors.email.message}</p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-phone">Téléphone</Label>
              <Input id="customer-phone" {...form.register("phone")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-mobile">Mobile</Label>
              <Input id="customer-mobile" {...form.register("mobile")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-city">Ville</Label>
              <Input id="customer-city" {...form.register("city")} />
            </div>
            <div className="space-y-2 sm:col-span-2">
              <Label htmlFor="customer-address">Adresse</Label>
              <Input id="customer-address" {...form.register("address")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-country">Pays</Label>
              <Input id="customer-country" {...form.register("country")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-postal">Code postal</Label>
              <Input id="customer-postal" {...form.register("postal_code")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-nif">NIF</Label>
              <Input id="customer-nif" {...form.register("fiscal_id")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-rccm">RCCM</Label>
              <Input id="customer-rccm" {...form.register("rccm")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-terms">Conditions de paiement</Label>
              <Input id="customer-terms" {...form.register("payment_terms")} placeholder="Comptant" />
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-days">Délai (jours)</Label>
              <Input id="customer-days" type="number" min={0} max={365} {...form.register("payment_terms_days")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="customer-limit">Plafond de crédit</Label>
              <Input id="customer-limit" type="number" min={0} step="0.01" {...form.register("credit_limit")} />
            </div>
            <div className="space-y-2 sm:col-span-2">
              <Label htmlFor="customer-notes">Notes</Label>
              <Input id="customer-notes" {...form.register("notes")} />
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={form.watch("is_active")}
              onCheckedChange={(checked) => form.setValue("is_active", checked === true)}
            />
            Client actif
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
