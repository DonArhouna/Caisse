import { useCallback, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import {
  DEFAULT_CURRENCY_FORMAT,
  formatMoney as formatMoneyValue,
  formatQuantity as formatQuantityValue,
  formatSignedQuantity as formatSignedQuantityValue,
  type CurrencyFormat,
} from "@/lib/money";
import { useAuthStore } from "@/stores/auth";

/**
 * Devise et décimales de la société active.
 *
 * 1. Source principale : le contexte d'authentification (`/auth/me`), donc
 *    aucun droit `companies:view` n'est nécessaire.
 * 2. Repli : appel aux endpoints d'organisation (sans permission particulière).
 * 3. Repli final : 2 décimales, sans symbole.
 */
export function useMoney() {
  const contexts = useAuthStore((state) => state.contexts);
  const companyId = useAuthStore((state) => state.context.company_id);
  const activeContext = contexts.find((item) => item.company_id === companyId);

  const contextFormat = useMemo<CurrencyFormat | null>(() => {
    if (!activeContext?.currency_code) return null;
    return {
      code: activeContext.currency_code,
      symbol: activeContext.currency_symbol ?? "",
      decimals: activeContext.currency_decimals ?? 2,
    };
  }, [activeContext]);

  const { data } = useQuery({
    queryKey: ["currency-format", companyId],
    queryFn: async (): Promise<CurrencyFormat> => {
      const [company, currencies] = await Promise.all([
        companyId === null ? Promise.resolve(null) : api.organization.company(companyId),
        api.organization.currencies(),
      ]);
      const list = Array.isArray(currencies) ? currencies : [];
      const currency = list.find((item) => item.code === company?.currency_code);
      if (!currency) return DEFAULT_CURRENCY_FORMAT;
      return { code: currency.code, symbol: currency.symbol, decimals: currency.decimals };
    },
    enabled: contextFormat === null && companyId !== null,
    staleTime: 5 * 60_000,
  });

  const format = useMemo(() => contextFormat ?? data ?? DEFAULT_CURRENCY_FORMAT, [contextFormat, data]);

  const money = useCallback(
    (value: string | number | null | undefined) => formatMoneyValue(value, format),
    [format]
  );
  const quantity = useCallback(
    (value: string | number | null | undefined, decimals = 3) => formatQuantityValue(value, decimals),
    []
  );
  const signedQuantity = useCallback(
    (value: string | number | null | undefined, decimals = 3) => formatSignedQuantityValue(value, decimals),
    []
  );

  return { currency: format, formatMoney: money, formatQuantity: quantity, formatSignedQuantity: signedQuantity };
}
