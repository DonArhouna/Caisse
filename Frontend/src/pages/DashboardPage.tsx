import { Building2, Store, ShieldCheck, KeyRound } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuthStore } from "@/stores/auth";

export function DashboardPage() {
  const { user, contexts, context, roles, permissions } = useAuthStore();
  const activeCompany = contexts.find((item) => item.company_id === context.company_id);
  const activeSite = activeCompany?.sites.find((site) => site.id === context.site_id);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">
          Bonjour{user?.full_name ? ` ${user.full_name}` : ""} 👋
        </h1>
        <p className="text-sm text-muted-foreground">Voici le contexte actif de votre session.</p>
      </div>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-2">
              <Building2 className="h-4 w-4" /> Société
            </CardDescription>
            <CardTitle className="truncate text-lg">{activeCompany?.company_name ?? "—"}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">{activeCompany?.company_code ?? "Aucune société"}</CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-2">
              <Store className="h-4 w-4" /> Site
            </CardDescription>
            <CardTitle className="truncate text-lg">{activeSite?.name ?? "Tous les sites"}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">{activeSite?.code ?? "—"}</CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4" /> Rôles actifs
            </CardDescription>
            <CardTitle className="text-lg">{roles.length}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-1">
            {roles.length === 0 ? (
              <span className="text-xs text-muted-foreground">Aucun rôle</span>
            ) : (
              roles.map((role) => (
                <Badge key={`${role.id}-${role.company_id ?? "all"}-${role.site_id ?? "all"}`} variant="secondary">
                  {role.name}
                </Badge>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-2">
              <KeyRound className="h-4 w-4" /> Permissions
            </CardDescription>
            <CardTitle className="text-lg">{user?.is_superuser ? "Toutes" : permissions.length}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            {user?.is_superuser ? "Compte super-administrateur" : "Permissions accordées dans ce contexte"}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Prochaines étapes</CardTitle>
          <CardDescription>La Phase 1 livre l'authentification, les utilisateurs et les permissions.</CardDescription>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground">
          Le point de vente, les articles et la caisse arriveront dans les phases suivantes.
        </CardContent>
      </Card>
    </div>
  );
}
