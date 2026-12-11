import { expect, test } from "@playwright/test";

/**
 * Caissier : `stock:view` seulement (pas `stock:adjust`, pas `companies:view`).
 * Prouve trois choses dans un vrai navigateur :
 * - /stock est accessible et les mouvements sont consultables ;
 * - aucun bouton d'ajustement n'est rendu ;
 * - les coûts sont masqués (« — », jamais « NaN ») car le Caissier n'a pas
 *   `stock:view_costs`, sans erreur console.
 */
const EMAIL = process.env.E2E_CASHIER_EMAIL ?? "caissier@e2e.local";
const PASSWORD = process.env.E2E_CASHIER_PASSWORD ?? "E2eCaissier!2026";

test.use({ baseURL: "http://localhost:3000" });

test("caissier : /stock sans ajustement, coûts masqués, aucune erreur console", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Mot de passe").fill(PASSWORD);
  await page.locator('form button[type="submit"]').click();
  await expect(page).toHaveURL(/\/dashboard/);

  // Les erreurs ne sont collectées qu'à partir de la page Stock.
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));

  await page.getByRole("link", { name: "Stock" }).click();
  await expect(page.getByRole("heading", { name: "Stock" })).toBeVisible();
  await expect(page.getByRole("cell", { name: /E2E-STOCK/ })).toBeVisible();

  // Aucun bouton d'ajustement : ni en-tête, ni ligne.
  await expect(page.getByRole("button", { name: "Ajuster le stock" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Ajuster / })).toHaveCount(0);

  // Coûts masqués sans `stock:view_costs` : « — », jamais « NaN ».
  const stockRow = page.getByRole("row", { name: /E2E-STOCK/ });
  await expect(stockRow.getByText("—").first()).toBeVisible();
  await expect(page.getByText("NaN")).toHaveCount(0);

  // L'historique reste consultable.
  await page.getByRole("tab", { name: "Mouvements" }).click();
  await expect(page.getByRole("cell", { name: /SEED-30/ })).toBeVisible();

  expect(errors).toEqual([]);
});
