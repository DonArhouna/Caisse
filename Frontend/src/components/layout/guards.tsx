import type { ReactNode } from "react";
import { Loader2, ShieldAlert } from "lucide-react";
import { Navigate, useLocation } from "react-router-dom";

import { usePermissions } from "@/hooks/use-permissions";
import { useAuthStore } from "@/stores/auth";

export function SessionLoader() {
  return (
    <div className="flex h-screen items-center justify-center">
      <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
      <span className="sr-only">Chargement de la session</span>
    </div>
  );
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const status = useAuthStore((state) => state.status);
  const location = useLocation();

  if (status === "loading") return <SessionLoader />;
  if (status !== "authenticated") {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }
  return <>{children}</>;
}

export function RequirePermission({ permission, children }: { permission: string; children: ReactNode }) {
  const { can } = usePermissions();

  if (!can(permission)) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
        <ShieldAlert className="h-10 w-10 text-muted-foreground" />
        <h2 className="text-lg font-semibold">Accès refusé</h2>
        <p className="max-w-sm text-sm text-muted-foreground">
          Votre rôle ne dispose pas de la permission <code className="rounded bg-muted px-1">{permission}</code>.
        </p>
      </div>
    );
  }
  return <>{children}</>;
}
