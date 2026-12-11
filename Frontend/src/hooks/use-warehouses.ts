import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import { useAuthStore } from "@/stores/auth";

/** Dépôts du site actif (tous les dépôts si aucun site n'est sélectionné). */
export function useWarehouses() {
  const siteId = useAuthStore((state) => state.context.site_id);

  return useQuery({
    queryKey: ["warehouses", siteId],
    queryFn: () => api.organization.warehouses(siteId),
    staleTime: 60_000,
  });
}
