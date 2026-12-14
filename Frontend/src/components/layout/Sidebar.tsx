import { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  Boxes,
  ChevronsLeft,
  ChevronsRight,
  LayoutDashboard,
  Package,
  ClipboardList,
  Contact,
  Settings,
  ShieldCheck,
  ShoppingCart,
  Tags,
  Truck,
  Users,
  Wallet,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { usePermissions } from "@/hooks/use-permissions";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/stores/auth";

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  permission?: string;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/dashboard", label: "Tableau de bord", icon: LayoutDashboard, permission: "dashboard:view" },
  { to: "/ventes", label: "Ventes", icon: ShoppingCart, permission: "sales:view" },
  { to: "/articles", label: "Articles", icon: Package, permission: "products:view" },
  { to: "/stock", label: "Stock", icon: Boxes, permission: "stock:view" },
  { to: "/clients", label: "Clients", icon: Contact, permission: "customers:view" },
  { to: "/fournisseurs", label: "Fournisseurs", icon: Truck, permission: "suppliers:view" },
  { to: "/achats", label: "Bons de commande", icon: ClipboardList, permission: "purchases:view" },
  { to: "/categories", label: "Catégories", icon: Tags, permission: "categories:view" },
  { to: "/caisse", label: "Caisse", icon: Wallet, permission: "cash:view" },
  { to: "/utilisateurs", label: "Utilisateurs", icon: Users, permission: "users:view" },
  { to: "/roles", label: "Rôles", icon: ShieldCheck, permission: "roles:view" },
  { to: "/parametres", label: "Paramètres", icon: Settings, permission: "settings:view" },
];

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  const { can } = usePermissions();
  const user = useAuthStore((state) => state.user);
  const contexts = useAuthStore((state) => state.contexts);
  const context = useAuthStore((state) => state.context);
  const activeCompany = contexts.find((item) => item.company_id === context.company_id);

  const items = NAV_ITEMS.filter((item) => !item.permission || can(item.permission));

  return (
    <aside
      className={cn(
        "flex h-full shrink-0 flex-col rounded-2xl border bg-background shadow-sm transition-[width] duration-200",
        collapsed ? "w-[76px]" : "w-64"
      )}
    >
      <div className="flex items-center gap-2 px-4 py-4">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary text-sm font-bold text-primary-foreground">
          CP
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold">Caisse POS</p>
            <p className="truncate text-xs text-muted-foreground">
              {activeCompany ? activeCompany.company_name : "Aucune société"}
            </p>
          </div>
        )}
      </div>

      <nav className="scrollbar-thin min-h-0 flex-1 overflow-y-auto px-2 py-2">
        <ul className="space-y-1">
          {items.map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                title={collapsed ? item.label : undefined}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition-colors",
                    isActive
                      ? "bg-primary/10 text-primary"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground",
                    collapsed && "justify-center px-0"
                  )
                }
              >
                <item.icon className="h-4 w-4 shrink-0" />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>

      <div className="border-t p-2">
        {!collapsed && user && (
          <p className="truncate px-2 pb-2 text-xs text-muted-foreground">{user.email}</p>
        )}
        <Button
          variant="ghost"
          size="sm"
          className={cn("w-full justify-start gap-2", collapsed && "justify-center")}
          onClick={() => setCollapsed((value) => !value)}
          aria-label={collapsed ? "Déployer le menu" : "Réduire le menu"}
        >
          {collapsed ? <ChevronsRight className="h-4 w-4" /> : <ChevronsLeft className="h-4 w-4" />}
          {!collapsed && <span>Réduire</span>}
        </Button>
      </div>
    </aside>
  );
}
