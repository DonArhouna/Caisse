import { useState } from "react";
import { Boxes, History, TriangleAlert } from "lucide-react";

import { AlertsTab } from "@/components/stock/AlertsTab";
import { LevelsTab } from "@/components/stock/LevelsTab";
import { MovementsTab } from "@/components/stock/MovementsTab";
import { cn } from "@/lib/utils";

type Tab = "levels" | "movements" | "alerts";

const TABS: { id: Tab; label: string; icon: typeof Boxes }[] = [
  { id: "levels", label: "Niveaux", icon: Boxes },
  { id: "movements", label: "Mouvements", icon: History },
  { id: "alerts", label: "Alertes", icon: TriangleAlert },
];

export function StockPage() {
  const [tab, setTab] = useState<Tab>("levels");

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Stock</h1>
        <p className="text-sm text-muted-foreground">Niveaux par dépôt, journal des mouvements et alertes.</p>
      </div>

      <div role="tablist" aria-label="Sections du stock" className="flex gap-1 rounded-xl border p-1">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => setTab(item.id)}
            className={cn(
              "flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors",
              tab === item.id ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-muted"
            )}
          >
            <item.icon className="h-4 w-4" />
            {item.label}
          </button>
        ))}
      </div>

      {tab === "levels" && <LevelsTab />}
      {tab === "movements" && <MovementsTab />}
      {tab === "alerts" && <AlertsTab />}
    </div>
  );
}
