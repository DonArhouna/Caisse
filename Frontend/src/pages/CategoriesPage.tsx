import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Pencil, Plus, Trash2 } from "lucide-react";
import { z } from "zod";

import { api, ApiError } from "@/api/client";
import type { Category } from "@/api/types";
import { Badge } from "@/components/ui/badge";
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
import { Skeleton } from "@/components/ui/skeleton";
import { usePermissions } from "@/hooks/use-permissions";

const schema = z.object({
  code: z.string().min(1, "Code requis").max(30),
  name: z.string().min(1, "Nom requis").max(100),
  description: z.string().max(500).optional(),
  parent_id: z.string().optional(),
  color: z.string().regex(/^#[0-9a-fA-F]{6}$/, "Couleur hexadécimale (#RRGGBB)"),
  icon: z.string().max(50).optional(),
  sort_order: z.coerce.number().int().min(0).max(9999),
  is_active: z.boolean(),
});

type FormValues = z.infer<typeof schema>;

const EMPTY: FormValues = {
  code: "",
  name: "",
  description: "",
  parent_id: "",
  color: "#2563eb",
  icon: "",
  sort_order: 0,
  is_active: true,
};

function flatten(nodes: Category[], depth = 0): { node: Category; depth: number }[] {
  return nodes.flatMap((node) => [{ node, depth }, ...flatten(node.children, depth + 1)]);
}

export function CategoriesPage() {
  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const [includeInactive, setIncludeInactive] = useState(false);
  const [editing, setEditing] = useState<Category | null>(null);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const categoriesQuery = useQuery({
    queryKey: ["categories", { includeInactive }],
    queryFn: () => api.categories.list(true, includeInactive),
  });

  const rows = useMemo(() => flatten(categoriesQuery.data ?? []), [categoriesQuery.data]);

  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  const openCreate = () => {
    setEditing(null);
    form.reset(EMPTY);
    setOpen(true);
  };

  const openEdit = (category: Category) => {
    setEditing(category);
    form.reset({
      code: category.code,
      name: category.name,
      description: category.description ?? "",
      parent_id: category.parent_id ? String(category.parent_id) : "",
      color: category.color ?? "#2563eb",
      icon: category.icon ?? "",
      sort_order: category.sort_order,
      is_active: category.is_active,
    });
    setOpen(true);
  };

  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const payload = {
        code: values.code,
        name: values.name,
        description: values.description || null,
        parent_id: values.parent_id ? Number(values.parent_id) : null,
        color: values.color,
        icon: values.icon || null,
        sort_order: values.sort_order,
        is_active: values.is_active,
      };
      return editing ? api.categories.update(editing.id, payload) : api.categories.create(payload);
    },
    onSuccess: () => {
      setOpen(false);
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["categories"] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Enregistrement impossible"),
  });

  const remove = useMutation({
    mutationFn: (id: number) => api.categories.remove(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["categories"] }),
    onError: (err) => setError(err instanceof ApiError ? err.message : "Suppression impossible"),
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Catégories</h1>
          <p className="text-sm text-muted-foreground">
            Hiérarchie sur 4 niveaux, couleur, icône et ordre d&apos;affichage.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-muted-foreground">
            <Checkbox checked={includeInactive} onCheckedChange={(checked) => setIncludeInactive(checked === true)} />
            Inactives
          </label>
          {can("categories:create") && (
            <Button onClick={openCreate}>
              <Plus className="h-4 w-4" /> Nouvelle catégorie
            </Button>
          )}
        </div>
      </div>

      {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

      {categoriesQuery.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : rows.length === 0 ? (
        <p className="rounded-xl border px-4 py-10 text-center text-sm text-muted-foreground">
          Aucune catégorie pour cette société.
        </p>
      ) : (
        <ul className="divide-y rounded-xl border">
          {rows.map(({ node, depth }) => (
            <li key={node.id} className="flex items-center gap-3 px-3 py-2" style={{ paddingLeft: 12 + depth * 24 }}>
              <ChevronRight className="h-3.5 w-3.5 text-muted-foreground" />
              <span
                className="h-3 w-3 shrink-0 rounded-full border"
                style={{ backgroundColor: node.color ?? "transparent" }}
                aria-hidden
              />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">
                  {node.name} <span className="ml-1 font-mono text-xs text-muted-foreground">{node.code}</span>
                </p>
                {node.description && <p className="truncate text-xs text-muted-foreground">{node.description}</p>}
              </div>
              {node.icon && <span className="hidden text-xs text-muted-foreground sm:inline">{node.icon}</span>}
              <Badge variant={node.is_active ? "secondary" : "outline"}>{node.is_active ? "Active" : "Inactive"}</Badge>
              <span className="w-8 text-right text-xs text-muted-foreground">{node.sort_order}</span>
              {can("categories:update") && (
                <Button variant="ghost" size="icon" aria-label={`Modifier ${node.name}`} onClick={() => openEdit(node)}>
                  <Pencil className="h-3.5 w-3.5" />
                </Button>
              )}
              {can("categories:delete") && (
                <Button
                  variant="ghost"
                  size="icon"
                  className="text-destructive"
                  aria-label={`Supprimer ${node.name}`}
                  onClick={() => {
                    if (window.confirm(`Supprimer la catégorie ${node.name} ?`)) remove.mutate(node.id);
                  }}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editing ? `Modifier ${editing.name}` : "Nouvelle catégorie"}</DialogTitle>
            <DialogDescription>Le code est unique par société.</DialogDescription>
          </DialogHeader>
          <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="cat-code">Code</Label>
                <Input id="cat-code" {...form.register("code")} placeholder="BOISSONS" />
                {form.formState.errors.code && (
                  <p className="text-xs text-destructive">{form.formState.errors.code.message}</p>
                )}
              </div>
              <div className="space-y-2">
                <Label htmlFor="cat-name">Nom</Label>
                <Input id="cat-name" {...form.register("name")} />
                {form.formState.errors.name && (
                  <p className="text-xs text-destructive">{form.formState.errors.name.message}</p>
                )}
              </div>
              <div className="space-y-2 sm:col-span-2">
                <Label htmlFor="cat-parent">Catégorie parente</Label>
                <select
                  id="cat-parent"
                  className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                  {...form.register("parent_id")}
                >
                  <option value="">Aucune (racine)</option>
                  {rows
                    .filter(({ node }) => node.id !== editing?.id)
                    .map(({ node, depth }) => (
                      <option key={node.id} value={node.id}>
                        {"— ".repeat(depth)}
                        {node.name}
                      </option>
                    ))}
                </select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="cat-color">Couleur</Label>
                <Input id="cat-color" type="color" className="h-9 p-1" {...form.register("color")} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="cat-icon">Icône (nom Lucide)</Label>
                <Input id="cat-icon" {...form.register("icon")} placeholder="Coffee" />
              </div>
              <div className="space-y-2">
                <Label htmlFor="cat-order">Ordre d&apos;affichage</Label>
                <Input id="cat-order" type="number" min={0} {...form.register("sort_order")} />
              </div>
              <div className="space-y-2 sm:col-span-2">
                <Label htmlFor="cat-desc">Description</Label>
                <Input id="cat-desc" {...form.register("description")} />
              </div>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={form.watch("is_active")}
                onCheckedChange={(checked) => form.setValue("is_active", checked === true)}
              />
              Catégorie active
            </label>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                Annuler
              </Button>
              <Button type="submit" disabled={save.isPending}>
                Enregistrer
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
