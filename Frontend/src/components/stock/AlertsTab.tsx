import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, PackageX, TrendingDown } from "lucide-react";

import { api } from "@/api/client";
import type { StockAlertRow } from "@/api/types";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useMoney } from "@/hooks/use-money";

function AlertList({ rows, empty, showExpiry }: { rows: StockAlertRow[]; empty: string; showExpiry?: boolean }) {
  const { formatQuantity } = useMoney();
  if (rows.length === 0) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <ul className="divide-y">
      {rows.map((row) => (
        <li key={row.product_id} className="flex items-center justify-between gap-2 py-2 text-sm">
          <div className="min-w-0">
            <p className="truncate font-medium">{row.product_name}</p>
            <p className="font-mono text-xs text-muted-foreground">{row.product_code}</p>
          </div>
          <div className="shrink-0 text-right text-xs tabular-nums text-muted-foreground">
            <p>qté {formatQuantity(row.quantity)}</p>
            {showExpiry ? (
              <p>{row.expiry_date ?? "—"}</p>
            ) : (
              <p>seuil {formatQuantity(row.stock_min)}</p>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}

/** Alertes : sous seuil, ruptures, péremption proche. */
export function AlertsTab() {
  const [expiryDays, setExpiryDays] = useState(30);

  const alertsQuery = useQuery({
    queryKey: ["stock", "alerts", expiryDays],
    queryFn: () => api.stock.alerts(expiryDays),
  });

  const data = alertsQuery.data;

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <label htmlFor="expiry-days">Péremption dans</label>
        <Input
          id="expiry-days"
          type="number"
          min={1}
          max={365}
          value={expiryDays}
          onChange={(event) => setExpiryDays(Math.max(1, Math.min(365, Number(event.target.value) || 1)))}
          className="w-24"
        />
        <span>jours</span>
      </div>

      {alertsQuery.isLoading ? (
        <div className="grid gap-3 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={index} className="h-48 w-full rounded-xl" />
          ))}
        </div>
      ) : (
        <div className="grid gap-3 lg:grid-cols-3">
          <Card>
            <CardHeader className="pb-2">
              <CardDescription className="flex items-center gap-2">
                <TrendingDown className="h-4 w-4" /> Sous le seuil
              </CardDescription>
              <CardTitle className="text-lg">{data?.low_stock.length ?? 0}</CardTitle>
            </CardHeader>
            <CardContent>
              <AlertList rows={data?.low_stock ?? []} empty="Aucun article sous le seuil." />
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription className="flex items-center gap-2">
                <PackageX className="h-4 w-4" /> Ruptures
              </CardDescription>
              <CardTitle className="text-lg">{data?.out_of_stock.length ?? 0}</CardTitle>
            </CardHeader>
            <CardContent>
              <AlertList rows={data?.out_of_stock ?? []} empty="Aucune rupture." />
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription className="flex items-center gap-2">
                <CalendarClock className="h-4 w-4" /> Péremption proche
              </CardDescription>
              <CardTitle className="text-lg">{data?.expiring_soon.length ?? 0}</CardTitle>
            </CardHeader>
            <CardContent>
              <AlertList rows={data?.expiring_soon ?? []} empty="Aucune péremption proche." showExpiry />
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
