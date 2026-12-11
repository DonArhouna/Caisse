/**
 * Formatage unique des montants et des quantités.
 *
 * La devise et le nombre de décimales viennent de la société active
 * (`companies.currency_code` + `currencies.decimals`). Aucune page ne doit
 * formater un montant par elle-même : tout passe par ce module.
 */

export interface CurrencyFormat {
  code: string;
  symbol: string;
  decimals: number;
}

export const DEFAULT_CURRENCY_FORMAT: CurrencyFormat = { code: "", symbol: "", decimals: 2 };

const LOCALE = "fr-FR";

/** Convertit une valeur API (chaîne décimale ou nombre) en nombre fini, sinon `null`. */
export function toNumber(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

/** Montant formaté avec les décimales de la devise (ex. « 1 050,65 FCFA »). */
export function formatMoney(
  value: string | number | null | undefined,
  format: CurrencyFormat = DEFAULT_CURRENCY_FORMAT,
  locale: string = LOCALE
): string {
  const amount = toNumber(value);
  if (amount === null) return "—";
  const text = new Intl.NumberFormat(locale, {
    minimumFractionDigits: format.decimals,
    maximumFractionDigits: format.decimals,
  }).format(amount);
  return format.symbol ? `${text} ${format.symbol}` : text;
}

export interface OrderLineAmounts {
  quantity: string | number;
  unit_price?: string | number | null;
  tax_rate?: string | number | null;
}

export interface OrderTotals {
  subtotal: number;
  totalTax: number;
  total: number;
}

/**
 * Totaux d'un document (BC, facture) : helper partagé par le formulaire et
 * l'affichage. Arrondi à 2 décimales, TVA calculée sur le HT de chaque ligne.
 */
export function computeOrderTotals(lines: OrderLineAmounts[]): OrderTotals {
  let subtotal = 0;
  let totalTax = 0;
  for (const line of lines) {
    const quantity = toNumber(line.quantity) ?? 0;
    const price = toNumber(line.unit_price) ?? 0;
    const base = Math.round(quantity * price * 100) / 100;
    const rate = toNumber(line.tax_rate) ?? 0;
    subtotal += base;
    totalTax += Math.round(base * rate) / 100;
  }
  subtotal = Math.round(subtotal * 100) / 100;
  totalTax = Math.round(totalTax * 100) / 100;
  return { subtotal, totalTax, total: Math.round((subtotal + totalTax) * 100) / 100 };
}

/** Quantité : jusqu'à 3 décimales, sans zéros inutiles (ex. « 12,875 »). */
export function formatQuantity(
  value: string | number | null | undefined,
  decimals = 3,
  locale: string = LOCALE
): string {
  const amount = toNumber(value);
  if (amount === null) return "—";
  return new Intl.NumberFormat(locale, { maximumFractionDigits: decimals }).format(amount);
}

/** Quantité signée : le signe porte le sens du mouvement (+ entrée, − sortie). */
export function formatSignedQuantity(
  value: string | number | null | undefined,
  decimals = 3,
  locale: string = LOCALE
): string {
  const amount = toNumber(value);
  if (amount === null) return "—";
  const text = formatQuantity(Math.abs(amount), decimals, locale);
  if (amount > 0) return `+${text}`;
  if (amount < 0) return `−${text}`;
  return text;
}
