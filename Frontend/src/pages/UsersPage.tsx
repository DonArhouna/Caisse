import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { KeyRound, Lock, MoreHorizontal, Pencil, Plus, Search, ShieldCheck, Unlock, UserX } from "lucide-react";

import { api, ApiError } from "@/api/client";
import type { ManagedUser } from "@/api/types";
import { DataTable } from "@/components/DataTable";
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
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { usePermissions } from "@/hooks/use-permissions";
import { useAuthStore } from "@/stores/auth";

const PAGE_SIZE = 10;

function formatDate(value: string | null) {
  if (!value) return "—";
  return new Date(value).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

export function UsersPage() {
  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const context = useAuthStore((state) => state.context);
  const contexts = useAuthStore((state) => state.contexts);

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [sorting, setSorting] = useState<SortingState>([{ id: "email", desc: false }]);
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<ManagedUser | null>(null);
  const [assigning, setAssigning] = useState<ManagedUser | null>(null);
  const [resetting, setResetting] = useState<ManagedUser | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(search);
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  const sort = sorting[0]?.id ?? "email";
  const order = sorting[0]?.desc ? "desc" : "asc";

  const usersQuery = useQuery({
    queryKey: ["users", { page, debouncedSearch, sort, order }],
    queryFn: () =>
      api.users.list({ page, page_size: PAGE_SIZE, search: debouncedSearch || undefined, sort, order }),
  });

  const rolesQuery = useQuery({
    queryKey: ["roles", context.company_id],
    queryFn: () => api.roles.list(context.company_id),
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["users"] });

  const createUser = useMutation({
    mutationFn: api.users.create,
    onSuccess: () => {
      setCreateOpen(false);
      setError(null);
      invalidate();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Création impossible"),
  });

  const updateUser = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Parameters<typeof api.users.update>[1] }) =>
      api.users.update(id, body),
    onSuccess: () => {
      setEditing(null);
      setError(null);
      invalidate();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Modification impossible"),
  });

  const removeUser = useMutation({
    mutationFn: (id: number) => api.users.remove(id),
    onSuccess: invalidate,
    onError: (err) => setError(err instanceof ApiError ? err.message : "Suppression impossible"),
  });

  const lockUser = useMutation({
    mutationFn: ({ id, lock }: { id: number; lock: boolean }) => api.users.lock(id, lock),
    onSuccess: invalidate,
    onError: (err) => setError(err instanceof ApiError ? err.message : "Action impossible"),
  });

  const resetPassword = useMutation({
    mutationFn: ({ id, password }: { id: number; password: string }) =>
      api.users.resetPassword(id, password),
    onSuccess: () => {
      setResetting(null);
      setError(null);
      invalidate();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Réinitialisation impossible"),
  });

  const columns = useMemo<ColumnDef<ManagedUser, unknown>[]>(
    () => [
      {
        id: "email",
        accessorKey: "email",
        header: "Utilisateur",
        enableSorting: true,
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="truncate font-medium">{row.original.full_name ?? row.original.email}</p>
            <p className="truncate text-xs text-muted-foreground">{row.original.email}</p>
          </div>
        ),
      },
      {
        id: "phone",
        accessorKey: "phone",
        header: "Téléphone",
        enableSorting: false,
        cell: ({ row }) => <span className="text-sm">{row.original.phone ?? "—"}</span>,
      },
      {
        id: "roles",
        header: "Rôles",
        enableSorting: false,
        cell: ({ row }) => (
          <div className="flex max-w-[240px] flex-wrap gap-1">
            {row.original.roles.length === 0 ? (
              <span className="text-xs text-muted-foreground">Aucun</span>
            ) : (
              row.original.roles.map((role) => (
                <Badge key={role.id} variant="secondary" title={role.role_name}>
                  {role.role_code}
                </Badge>
              ))
            )}
          </div>
        ),
      },
      {
        id: "is_active",
        accessorKey: "is_active",
        header: "Statut",
        enableSorting: true,
        cell: ({ row }) =>
          row.original.is_locked ? (
            <Badge variant="destructive">Verrouillé</Badge>
          ) : row.original.is_active ? (
            <Badge>Actif</Badge>
          ) : (
            <Badge variant="outline">Inactif</Badge>
          ),
      },
      {
        id: "last_login_at",
        accessorKey: "last_login_at",
        header: "Dernière connexion",
        enableSorting: true,
        cell: ({ row }) => <span className="text-xs text-muted-foreground">{formatDate(row.original.last_login_at)}</span>,
      },
      {
        id: "actions",
        header: "",
        enableSorting: false,
        cell: ({ row }) => (
          <div className="text-right">
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="icon" aria-label="Actions">
                  <MoreHorizontal className="h-4 w-4" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                {can("users:update") && (
                  <DropdownMenuItem onClick={() => setEditing(row.original)}>
                    <Pencil className="h-4 w-4" /> Modifier
                  </DropdownMenuItem>
                )}
                {can("roles:assign") && (
                  <DropdownMenuItem onClick={() => setAssigning(row.original)}>
                    <ShieldCheck className="h-4 w-4" /> Affectations
                  </DropdownMenuItem>
                )}
                {can("users:reset_password") && (
                  <DropdownMenuItem onClick={() => setResetting(row.original)}>
                    <KeyRound className="h-4 w-4" /> Réinitialiser le mot de passe
                  </DropdownMenuItem>
                )}
                {can("users:update") && (
                  <DropdownMenuItem
                    onClick={() => lockUser.mutate({ id: row.original.id, lock: !row.original.is_locked })}
                  >
                    {row.original.is_locked ? <Unlock className="h-4 w-4" /> : <Lock className="h-4 w-4" />}
                    {row.original.is_locked ? "Déverrouiller" : "Verrouiller"}
                  </DropdownMenuItem>
                )}
                {can("users:delete") && (
                  <>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                      className="text-destructive focus:text-destructive"
                      onClick={() => {
                        if (window.confirm(`Désactiver ${row.original.email} ?`)) removeUser.mutate(row.original.id);
                      }}
                    >
                      <UserX className="h-4 w-4" /> Désactiver
                    </DropdownMenuItem>
                  </>
                )}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        ),
      },
    ],
    [can, lockUser, removeUser]
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Utilisateurs</h1>
          <p className="text-sm text-muted-foreground">Comptes, statuts et affectations de la société active.</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Rechercher…"
              className="w-full pl-9 sm:w-64"
            />
          </div>
          {can("users:create") && (
            <Button onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" /> Nouvel utilisateur
            </Button>
          )}
        </div>
      </div>

      {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

      <DataTable
        columns={columns}
        data={usersQuery.data?.items ?? []}
        total={usersQuery.data?.total ?? 0}
        page={usersQuery.data?.page ?? page}
        pageSize={usersQuery.data?.page_size ?? PAGE_SIZE}
        pages={usersQuery.data?.pages ?? 0}
        isLoading={usersQuery.isLoading}
        sorting={sorting}
        onSortingChange={(next) => {
          setSorting(next);
          setPage(1);
        }}
        onPageChange={setPage}
        emptyMessage="Aucun utilisateur trouvé"
      />

      <CreateUserDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        pending={createUser.isPending}
        onSubmit={(values) => createUser.mutate(values)}
      />

      <EditUserDialog
        user={editing}
        onOpenChange={(open) => !open && setEditing(null)}
        pending={updateUser.isPending}
        onSubmit={(id, body) => updateUser.mutate({ id, body })}
      />

      <AssignRolesDialog
        user={assigning}
        roles={rolesQuery.data ?? []}
        companyId={context.company_id}
        sites={contexts.find((item) => item.company_id === context.company_id)?.sites ?? []}
        onOpenChange={(open) => !open && setAssigning(null)}
        onDone={() => {
          setAssigning(null);
          invalidate();
        }}
        onError={setError}
      />

      <ResetPasswordDialog
        user={resetting}
        pending={resetPassword.isPending}
        onOpenChange={(open) => !open && setResetting(null)}
        onSubmit={(id, password) => resetPassword.mutate({ id, password })}
      />
    </div>
  );
}

interface CreateValues {
  email: string;
  password: string;
  full_name?: string;
  phone?: string;
  is_active: boolean;
}

function CreateUserDialog({
  open,
  onOpenChange,
  pending,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pending: boolean;
  onSubmit: (values: CreateValues) => void;
}) {
  const [values, setValues] = useState<CreateValues>({
    email: "",
    password: "",
    full_name: "",
    phone: "",
    is_active: true,
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Nouvel utilisateur</DialogTitle>
          <DialogDescription>Le compte sera rattaché à la société active via ses affectations.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2 sm:col-span-2">
            <Label htmlFor="new-email">Email</Label>
            <Input
              id="new-email"
              type="email"
              value={values.email}
              onChange={(event) => setValues({ ...values, email: event.target.value })}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="new-name">Nom complet</Label>
            <Input
              id="new-name"
              value={values.full_name}
              onChange={(event) => setValues({ ...values, full_name: event.target.value })}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="new-phone">Téléphone</Label>
            <Input
              id="new-phone"
              value={values.phone}
              onChange={(event) => setValues({ ...values, phone: event.target.value })}
            />
          </div>
          <div className="space-y-2 sm:col-span-2">
            <Label htmlFor="new-password">Mot de passe provisoire</Label>
            <Input
              id="new-password"
              type="password"
              value={values.password}
              onChange={(event) => setValues({ ...values, password: event.target.value })}
            />
          </div>
          <label className="flex items-center gap-2 text-sm sm:col-span-2">
            <Checkbox
              checked={values.is_active}
              onCheckedChange={(checked) => setValues({ ...values, is_active: checked === true })}
            />
            Compte actif
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Annuler
          </Button>
          <Button
            disabled={pending || !values.email || values.password.length < 8}
            onClick={() => onSubmit(values)}
          >
            Créer
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function EditUserDialog({
  user,
  onOpenChange,
  pending,
  onSubmit,
}: {
  user: ManagedUser | null;
  onOpenChange: (open: boolean) => void;
  pending: boolean;
  onSubmit: (id: number, body: { full_name?: string | null; phone?: string | null; is_active?: boolean }) => void;
}) {
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [active, setActive] = useState(true);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name ?? "");
      setPhone(user.phone ?? "");
      setActive(user.is_active);
    }
  }, [user]);

  return (
    <Dialog open={Boolean(user)} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Modifier {user?.email}</DialogTitle>
          <DialogDescription>Mettez à jour les informations du compte.</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="edit-name">Nom complet</Label>
            <Input id="edit-name" value={fullName} onChange={(event) => setFullName(event.target.value)} />
          </div>
          <div className="space-y-2">
            <Label htmlFor="edit-phone">Téléphone</Label>
            <Input id="edit-phone" value={phone} onChange={(event) => setPhone(event.target.value)} />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={active} onCheckedChange={(checked) => setActive(checked === true)} />
            Compte actif
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Annuler
          </Button>
          <Button
            disabled={pending || !user}
            onClick={() =>
              user && onSubmit(user.id, { full_name: fullName || null, phone: phone || null, is_active: active })
            }
          >
            Enregistrer
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function AssignRolesDialog({
  user,
  roles,
  companyId,
  sites,
  onOpenChange,
  onDone,
  onError,
}: {
  user: ManagedUser | null;
  roles: { id: number; code: string; name: string }[];
  companyId: number | null;
  sites: { id: number; name: string }[];
  onOpenChange: (open: boolean) => void;
  onDone: () => void;
  onError: (message: string) => void;
}) {
  const [selected, setSelected] = useState<number[]>([]);
  const [siteId, setSiteId] = useState<string>("");

  useEffect(() => {
    if (user) {
      setSelected(user.roles.filter((role) => role.company_id === companyId).map((role) => role.role_id));
      const site = user.roles.find((role) => role.company_id === companyId)?.site_id;
      setSiteId(site ? String(site) : "");
    }
  }, [user, companyId]);

  const mutation = useMutation({
    mutationFn: async () => {
      if (!user || companyId === null) return;
      const others = user.roles
        .filter((role) => role.company_id !== companyId)
        .map((role) => ({ role_id: role.role_id, company_id: role.company_id, site_id: role.site_id }));
      const mine = selected.map((roleId) => ({
        role_id: roleId,
        company_id: companyId,
        site_id: siteId ? Number(siteId) : null,
      }));
      return api.users.setRoles(user.id, [...others, ...mine]);
    },
    onSuccess: onDone,
    onError: (err) => onError(err instanceof ApiError ? err.message : "Affectation impossible"),
  });

  return (
    <Dialog open={Boolean(user)} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Affectations de {user?.email}</DialogTitle>
          <DialogDescription>Rôles accordés sur la société active, éventuellement limités à un site.</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-2">
            <Label>Site (optionnel)</Label>
            <select
              className="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm"
              value={siteId}
              onChange={(event) => setSiteId(event.target.value)}
            >
              <option value="">Tous les sites</option>
              {sites.map((site) => (
                <option key={site.id} value={site.id}>
                  {site.name}
                </option>
              ))}
            </select>
          </div>
          <div className="max-h-64 space-y-2 overflow-y-auto rounded-lg border p-3">
            {roles.length === 0 && <p className="text-sm text-muted-foreground">Aucun rôle disponible.</p>}
            {roles.map((role) => (
              <label key={role.id} className="flex items-center gap-2 text-sm">
                <Checkbox
                  checked={selected.includes(role.id)}
                  onCheckedChange={(checked) =>
                    setSelected((current) =>
                      checked === true ? [...current, role.id] : current.filter((id) => id !== role.id)
                    )
                  }
                />
                <span className="font-medium">{role.name}</span>
                <span className="text-xs text-muted-foreground">{role.code}</span>
              </label>
            ))}
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Annuler
          </Button>
          <Button disabled={mutation.isPending || companyId === null} onClick={() => mutation.mutate()}>
            Enregistrer
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ResetPasswordDialog({
  user,
  pending,
  onOpenChange,
  onSubmit,
}: {
  user: ManagedUser | null;
  pending: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: (id: number, password: string) => void;
}) {
  const [password, setPassword] = useState("");

  useEffect(() => setPassword(""), [user]);

  return (
    <Dialog open={Boolean(user)} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Réinitialiser le mot de passe</DialogTitle>
          <DialogDescription>
            {user?.email} devra définir un nouveau mot de passe à la prochaine connexion.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label htmlFor="reset-password">Nouveau mot de passe</Label>
          <Input
            id="reset-password"
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Annuler
          </Button>
          <Button disabled={pending || password.length < 8} onClick={() => user && onSubmit(user.id, password)}>
            Réinitialiser
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
