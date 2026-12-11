import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { api, ApiError } from "@/api/client";
import type { SupplierContact, SupplierContactInput } from "@/api/types";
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
  name: z.string().min(1, "Nom requis").max(200),
  role: z.string().max(100).optional(),
  email: z.string().email("Email invalide").max(255).or(z.literal("")),
  phone: z.string().max(50).optional(),
  mobile: z.string().max(50).optional(),
  is_primary: z.boolean(),
});

type FormValues = z.infer<typeof schema>;

const EMPTY: FormValues = { name: "", role: "", email: "", phone: "", mobile: "", is_primary: false };

/** L'API remplace la liste complète des contacts : on renvoie l'existant + le nouveau. */
function mergeContacts(existing: SupplierContact[], created: FormValues): SupplierContactInput[] {
  return [
    ...existing.map((contact) => ({
      name: contact.name,
      role: contact.role,
      email: contact.email,
      phone: contact.phone,
      mobile: contact.mobile,
      is_primary: contact.is_primary,
      notes: contact.notes,
    })),
    {
      name: created.name,
      role: created.role || null,
      email: created.email || null,
      phone: created.phone || null,
      mobile: created.mobile || null,
      is_primary: created.is_primary,
      notes: null,
    },
  ];
}

interface ContactDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  supplierId: number;
  contacts: SupplierContact[];
}

export function ContactDialog({ open, onOpenChange, supplierId, contacts }: ContactDialogProps) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  useEffect(() => {
    if (!open) return;
    setError(null);
    form.reset(EMPTY);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const save = useMutation({
    mutationFn: (values: FormValues) =>
      api.suppliers.update(supplierId, { contacts: mergeContacts(contacts, values) }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["supplier", supplierId] });
      onOpenChange(false);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Ajout impossible"),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Ajouter un contact</DialogTitle>
          <DialogDescription>Les contacts existants sont conservés.</DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="contact-name">Nom</Label>
              <Input id="contact-name" {...form.register("name")} />
              {form.formState.errors.name && (
                <p className="text-xs text-destructive">{form.formState.errors.name.message}</p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="contact-role">Fonction</Label>
              <Input id="contact-role" {...form.register("role")} placeholder="Comptabilité" />
            </div>
            <div className="space-y-2">
              <Label htmlFor="contact-email">Email</Label>
              <Input id="contact-email" type="email" {...form.register("email")} />
              {form.formState.errors.email && (
                <p className="text-xs text-destructive">{form.formState.errors.email.message}</p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="contact-phone">Téléphone</Label>
              <Input id="contact-phone" {...form.register("phone")} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="contact-mobile">Mobile</Label>
              <Input id="contact-mobile" {...form.register("mobile")} />
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={form.watch("is_primary")}
              onCheckedChange={(checked) => form.setValue("is_primary", checked === true)}
            />
            Contact principal
          </label>
          {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Annuler
            </Button>
            <Button type="submit" disabled={save.isPending}>
              Ajouter
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
