import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { KeyRound, Loader2 } from "lucide-react";

import { api, ApiError } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useAuthStore } from "@/stores/auth";

const passwordSchema = z
  .object({
    current_password: z.string().min(1, "Mot de passe actuel requis"),
    new_password: z.string().min(8, "Au moins 8 caractères"),
    confirm: z.string().min(8, "Confirmation requise"),
  })
  .refine((values) => values.new_password === values.confirm, {
    path: ["confirm"],
    message: "Les mots de passe ne correspondent pas",
  });

type PasswordValues = z.infer<typeof passwordSchema>;

function formatDate(value: string | null) {
  if (!value) return "—";
  return new Date(value).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

export function ProfilePage() {
  const { user, roles } = useAuthStore();

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<PasswordValues>({
    resolver: zodResolver(passwordSchema),
    defaultValues: { current_password: "", new_password: "", confirm: "" },
  });

  const changePassword = useMutation({
    mutationFn: (values: PasswordValues) => api.auth.changePassword(values.current_password, values.new_password),
    onSuccess: () => reset(),
  });

  const history = useQuery({ queryKey: ["auth", "login-history"], queryFn: () => api.auth.loginHistory(20) });

  const passwordError =
    changePassword.error instanceof ApiError
      ? changePassword.error.message
      : changePassword.error
        ? "Modification impossible"
        : null;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Mon profil</h1>
        <p className="text-sm text-muted-foreground">Informations du compte et sécurité.</p>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-lg">Informations</CardTitle>
            <CardDescription>Fournies par votre administrateur.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Nom</span>
              <span className="font-medium">{user?.full_name ?? "—"}</span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Email</span>
              <span className="font-medium">{user?.email}</span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Téléphone</span>
              <span className="font-medium">{user?.phone ?? "—"}</span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted-foreground">Dernière connexion</span>
              <span className="font-medium">{formatDate(user?.last_login_at ?? null)}</span>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-muted-foreground">Rôles</span>
              <div className="flex flex-wrap gap-1">
                {roles.length === 0 ? (
                  <span className="text-xs text-muted-foreground">Aucun</span>
                ) : (
                  roles.map((role) => (
                    <Badge key={`${role.id}-${role.company_id ?? "all"}-${role.site_id ?? "all"}`} variant="secondary">
                      {role.name}
                    </Badge>
                  ))
                )}
              </div>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-lg">Changer le mot de passe</CardTitle>
            <CardDescription>Toutes vos sessions seront révoquées après le changement.</CardDescription>
          </CardHeader>
          <CardContent>
            <form className="space-y-4" onSubmit={handleSubmit((values) => changePassword.mutate(values))}>
              <div className="space-y-2">
                <Label htmlFor="current">Mot de passe actuel</Label>
                <Input id="current" type="password" {...register("current_password")} />
                {errors.current_password && (
                  <p className="text-xs text-destructive">{errors.current_password.message}</p>
                )}
              </div>
              <div className="space-y-2">
                <Label htmlFor="new">Nouveau mot de passe</Label>
                <Input id="new" type="password" {...register("new_password")} />
                {errors.new_password && <p className="text-xs text-destructive">{errors.new_password.message}</p>}
              </div>
              <div className="space-y-2">
                <Label htmlFor="confirm">Confirmer</Label>
                <Input id="confirm" type="password" {...register("confirm")} />
                {errors.confirm && <p className="text-xs text-destructive">{errors.confirm.message}</p>}
              </div>
              {passwordError && (
                <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{passwordError}</p>
              )}
              {changePassword.isSuccess && (
                <p className="rounded-lg bg-primary/10 px-3 py-2 text-sm text-primary">Mot de passe modifié.</p>
              )}
              <Button type="submit" disabled={changePassword.isPending}>
                {changePassword.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <KeyRound className="h-4 w-4" />}
                Modifier
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Historique de connexion</CardTitle>
          <CardDescription>Vos 20 dernières tentatives.</CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Date</TableHead>
                <TableHead>Résultat</TableHead>
                <TableHead>Motif</TableHead>
                <TableHead>Adresse IP</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(history.data ?? []).length === 0 ? (
                <TableRow>
                  <TableCell colSpan={4} className="h-16 text-center text-sm text-muted-foreground">
                    Aucun historique
                  </TableCell>
                </TableRow>
              ) : (
                (history.data ?? []).map((entry) => (
                  <TableRow key={entry.id}>
                    <TableCell className="text-xs">{formatDate(entry.logged_at)}</TableCell>
                    <TableCell>
                      <Badge variant={entry.success ? "default" : "destructive"}>
                        {entry.success ? "Succès" : "Échec"}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">{entry.failure_reason ?? "—"}</TableCell>
                    <TableCell className="text-xs">{entry.ip_address ?? "—"}</TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
