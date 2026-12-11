import { Fragment, useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Save, Trash2 } from "lucide-react";

import { api, ApiError } from "@/api/client";
import type { PermissionMatrix } from "@/api/types";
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
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { usePermissions } from "@/hooks/use-permissions";
import { useAuthStore } from "@/stores/auth";

type Draft = Record<number, Set<string>>;

function buildDraft(matrix: PermissionMatrix | undefined): Draft {
  if (!matrix) return {};
  const draft: Draft = {};
  matrix.roles.forEach((role) => {
    draft[role.id] = new Set(role.permissions);
  });
  return draft;
}

export function RolesPage() {
  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const context = useAuthStore((state) => state.context);
  const [draft, setDraft] = useState<Draft>({});
  const [createOpen, setCreateOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const matrixQuery = useQuery({
    queryKey: ["roles", "matrix", context.company_id],
    queryFn: () => api.roles.matrix(context.company_id),
  });

  useEffect(() => {
    if (matrixQuery.data) setDraft(buildDraft(matrixQuery.data));
  }, [matrixQuery.data]);

  const saveRole = useMutation({
    mutationFn: ({ roleId, permissions }: { roleId: number; permissions: string[] }) =>
      api.roles.setPermissions(roleId, permissions),
    onSuccess: () => {
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["roles"] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Enregistrement impossible"),
  });

  const createRole = useMutation({
    mutationFn: api.roles.create,
    onSuccess: () => {
      setCreateOpen(false);
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["roles"] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Création impossible"),
  });

  const deleteRole = useMutation({
    mutationFn: (roleId: number) => api.roles.remove(roleId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["roles"] }),
    onError: (err) => setError(err instanceof ApiError ? err.message : "Suppression impossible"),
  });

  const grouped = useMemo(() => {
    const rows = matrixQuery.data?.matrix ?? [];
    const byModule = new Map<string, typeof rows>();
    rows.forEach((row) => {
      byModule.set(row.module, [...(byModule.get(row.module) ?? []), row]);
    });
    return Array.from(byModule.entries());
  }, [matrixQuery.data]);

  const isDirty = (roleId: number, permissions: string[]) => {
    const current = draft[roleId];
    if (!current) return false;
    if (current.size !== permissions.length) return true;
    return permissions.some((code) => !current.has(code));
  };

  const toggle = (roleId: number, code: string, checked: boolean) => {
    setDraft((current) => {
      const next = new Set(current[roleId] ?? []);
      if (checked) next.add(code);
      else next.delete(code);
      return { ...current, [roleId]: next };
    });
  };

  if (matrixQuery.isLoading) {
    return <Skeleton className="h-96 w-full" />;
  }

  const roles = matrixQuery.data?.roles ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Rôles et permissions</h1>
          <p className="text-sm text-muted-foreground">
            Cochez les permissions par rôle, puis enregistrez le rôle modifié.
          </p>
        </div>
        {can("roles:create") && (
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" /> Nouveau rôle
          </Button>
        )}
      </div>

      {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

      <div className="overflow-x-auto rounded-xl border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="sticky left-0 z-10 min-w-[240px] bg-background">Permission</TableHead>
              {roles.map((role) => (
                <TableHead key={role.id} className="min-w-[150px] text-center">
                  <div className="flex flex-col items-center gap-1">
                    <span className="text-sm font-semibold normal-case text-foreground">{role.name}</span>
                    <Badge variant={role.is_system ? "secondary" : "outline"}>{role.code}</Badge>
                    {isDirty(role.id, role.permissions) && can("roles:update") && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="mt-1 h-7"
                        disabled={saveRole.isPending}
                        onClick={() => saveRole.mutate({ roleId: role.id, permissions: Array.from(draft[role.id] ?? []) })}
                      >
                        <Save className="h-3 w-3" /> Enregistrer
                      </Button>
                    )}
                  </div>
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {grouped.map(([module, rows]) => (
              <Fragment key={module}>
                <TableRow className="bg-muted/40 hover:bg-muted/40">
                  <TableCell colSpan={roles.length + 1} className="py-2 text-xs font-semibold uppercase tracking-wide">
                    {module}
                  </TableCell>
                </TableRow>
                {rows.map((row) => (
                  <TableRow key={row.permission}>
                    <TableCell className="sticky left-0 z-10 bg-background">
                      <span className="font-mono text-xs">{row.permission}</span>
                    </TableCell>
                    {roles.map((role) => (
                      <TableCell key={`${role.id}-${row.permission}`} className="text-center">
                        <div className="flex justify-center">
                          <Checkbox
                            checked={draft[role.id]?.has(row.permission) ?? false}
                            disabled={!can("roles:update")}
                            onCheckedChange={(checked) => toggle(role.id, row.permission, checked === true)}
                          />
                        </div>
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </Fragment>
            ))}
          </TableBody>
        </Table>
      </div>

      <div className="space-y-2">
        <h2 className="text-sm font-semibold">Gérer les rôles</h2>
        <div className="flex flex-wrap gap-2">
          {roles.map((role) => (
            <div key={role.id} className="flex items-center gap-2 rounded-xl border px-3 py-2 text-sm">
              <span className="font-medium">{role.name}</span>
              <span className="text-xs text-muted-foreground">{role.permissions.length} permissions</span>
              {can("roles:delete") && !role.is_system && (
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7 text-destructive"
                  aria-label={`Supprimer ${role.name}`}
                  onClick={() => {
                    if (window.confirm(`Supprimer le rôle ${role.name} ?`)) deleteRole.mutate(role.id);
                  }}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              )}
            </div>
          ))}
        </div>
      </div>

      <CreateRoleDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        pending={createRole.isPending}
        onSubmit={(values) => createRole.mutate({ ...values, company_id: context.company_id })}
      />
    </div>
  );
}

function CreateRoleDialog({
  open,
  onOpenChange,
  pending,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pending: boolean;
  onSubmit: (values: { code: string; name: string; description: string | null; permissions: string[] }) => void;
}) {
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Nouveau rôle</DialogTitle>
          <DialogDescription>Les permissions se cochent ensuite dans la matrice.</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="role-code">Code</Label>
            <Input
              id="role-code"
              value={code}
              onChange={(event) => setCode(event.target.value.toLowerCase().replace(/[^a-z0-9_-]/g, ""))}
              placeholder="superviseur"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="role-name">Nom</Label>
            <Input id="role-name" value={name} onChange={(event) => setName(event.target.value)} />
          </div>
          <div className="space-y-2">
            <Label htmlFor="role-description">Description</Label>
            <Input
              id="role-description"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Annuler
          </Button>
          <Button
            disabled={pending || code.length < 2 || name.length < 2}
            onClick={() =>
              onSubmit({ code, name, description: description || null, permissions: [] })
            }
          >
            Créer
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
