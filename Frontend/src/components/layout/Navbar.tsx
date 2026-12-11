import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Building2, ChevronDown, LogOut, Moon, Store, Sun, UserRound } from "lucide-react";

import { api } from "@/api/client";
import type { TokenPair } from "@/api/types";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useAuthStore } from "@/stores/auth";
import { applyTheme, useThemeStore } from "@/stores/theme";

function initials(name: string | null, email: string) {
  const source = name?.trim() || email;
  return source
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
}

export function Navbar() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { user, contexts, context, setAccessToken, clear } = useAuthStore();
  const mode = useThemeStore((state) => state.mode);
  const toggleTheme = useThemeStore((state) => state.toggle);

  const activeCompany = contexts.find((item) => item.company_id === context.company_id);
  const activeSite = activeCompany?.sites.find((site) => site.id === context.site_id);

  const switchContext = useMutation({
    mutationFn: async ({ companyId, siteId }: { companyId: number; siteId: number | null }) =>
      api.auth.switchContext(companyId, siteId),
    onSuccess: async (tokens: TokenPair) => {
      setAccessToken(tokens.access_token);
      await queryClient.invalidateQueries();
      const me = await api.auth.me();
      useAuthStore.getState().setMe(me);
      navigate(0);
    },
  });

  const logout = useMutation({
    // Le refresh token est un cookie HttpOnly : la déconnexion le révoque côté serveur.
    mutationFn: async () => api.auth.logout(),
    onSettled: () => {
      clear();
      queryClient.clear();
      navigate("/login", { replace: true });
    },
  });

  const onToggleTheme = () => {
    toggleTheme();
    applyTheme(mode === "light" ? "dark" : "light");
  };

  return (
    <header className="flex shrink-0 items-center gap-3 rounded-2xl border bg-background px-3 py-2 shadow-sm">
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="sm" className="h-9 gap-2 rounded-xl">
            <Building2 className="h-4 w-4" />
            <span className="max-w-[180px] truncate">
              {activeCompany ? activeCompany.company_name : "Choisir une société"}
            </span>
            <ChevronDown className="h-3.5 w-3.5 opacity-60" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-72">
          <DropdownMenuLabel>Contexte de travail</DropdownMenuLabel>
          {contexts.length === 0 && (
            <DropdownMenuItem disabled>Aucune société disponible</DropdownMenuItem>
          )}
          {contexts.map((company) => (
            <DropdownMenuCheckboxItem
              key={company.company_id}
              checked={context.company_id === company.company_id}
              onCheckedChange={() => switchContext.mutate({ companyId: company.company_id, siteId: null })}
            >
              {company.company_name}
              <span className="ml-2 text-xs text-muted-foreground">{company.company_code}</span>
            </DropdownMenuCheckboxItem>
          ))}
          {activeCompany && activeCompany.sites.length > 0 && (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuSub>
                <DropdownMenuSubTrigger>
                  <Store className="mr-2 h-4 w-4" />
                  {activeSite ? activeSite.name : "Tous les sites"}
                </DropdownMenuSubTrigger>
                <DropdownMenuSubContent>
                  <DropdownMenuCheckboxItem
                    checked={context.site_id === null}
                    onCheckedChange={() =>
                      activeCompany && switchContext.mutate({ companyId: activeCompany.company_id, siteId: null })
                    }
                  >
                    Tous les sites
                  </DropdownMenuCheckboxItem>
                  {activeCompany.sites.map((site) => (
                    <DropdownMenuCheckboxItem
                      key={site.id}
                      checked={context.site_id === site.id}
                      onCheckedChange={() =>
                        switchContext.mutate({ companyId: activeCompany.company_id, siteId: site.id })
                      }
                    >
                      {site.name}
                      <span className="ml-2 text-xs text-muted-foreground">{site.code}</span>
                    </DropdownMenuCheckboxItem>
                  ))}
                </DropdownMenuSubContent>
              </DropdownMenuSub>
            </>
          )}
        </DropdownMenuContent>
      </DropdownMenu>

      <div className="flex-1" />

      <Button
        variant="ghost"
        size="icon"
        className="rounded-xl"
        onClick={onToggleTheme}
        aria-label="Basculer le thème"
      >
        {mode === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
      </Button>

      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="sm" className="h-9 gap-2 rounded-xl px-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
              {user ? initials(user.full_name, user.email) : "?"}
            </span>
            <span className="hidden max-w-[140px] truncate text-sm sm:inline">
              {user?.full_name ?? user?.email ?? "Utilisateur"}
            </span>
            <ChevronDown className="h-3.5 w-3.5 opacity-60" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-56">
          <DropdownMenuLabel>{user?.email}</DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={() => navigate("/profil")}>
            <UserRound className="h-4 w-4" /> Mon profil
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => logout.mutate()}>
            <LogOut className="h-4 w-4" /> Déconnexion
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  );
}
