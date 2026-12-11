import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import { AgingTable } from "@/components/suppliers/AgingTable";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

export function AgingPage() {
  const agingQuery = useQuery({
    queryKey: ["suppliers", "aging"],
    queryFn: () => api.purchasing.aging(),
  });

  const data = agingQuery.data;

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Balance âgée fournisseurs</h1>
          <p className="text-sm text-muted-foreground">
            Dettes par tranche d&apos;échéance : non échu, 1-30, 31-60, 61-90 et plus de 90 jours.
          </p>
        </div>
        <Button variant="outline" asChild>
          <Link to="/fournisseurs">
            <ArrowLeft className="h-4 w-4" /> Fournisseurs
          </Link>
        </Button>
      </div>

      {agingQuery.isLoading ? (
        <Skeleton className="h-64 w-full" />
      ) : agingQuery.isError ? (
        <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">
          Balance âgée indisponible.
        </p>
      ) : data ? (
        <AgingTable rows={data.suppliers} totals={data} asOf={data.as_of} />
      ) : null}
    </div>
  );
}
