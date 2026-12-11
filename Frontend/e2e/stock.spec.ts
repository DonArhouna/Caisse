import { expect, test, type APIRequestContext } from "@playwright/test";

/**
 * Test de bout en bout contre l'API DE TEST (port 8090, base `casse_pos_test`).
 * Aucun `page.route` : tout passe par le vrai backend et la vraie base de test.
 *
 * Jeu de données (scripts/seed_e2e.py) :
 * - E2E-STOCK : stock 0, seuil 10 → apparaît dans le filtre « stock bas » ;
 * - E2E-BULK : 30 mouvements → deux pages dans l'historique.
 */
const API_URL = process.env.E2E_API_URL ?? "http://127.0.0.1:8090/api/v1";
const EMAIL = process.env.E2E_EMAIL ?? "admin@e2e.local";
const PASSWORD = process.env.E2E_PASSWORD ?? "E2eAdmin!2026";
const STOCK_PRODUCT = "E2E-STOCK";
const BULK_PRODUCT = "E2E-BULK";

// L'API autorise l'origine http://localhost:3000 (CORS).
test.use({ baseURL: "http://localhost:3000" });

async function apiHeaders(request: APIRequestContext): Promise<Record<string, string>> {
  const response = await request.post(`${API_URL}/auth/login`, { data: { email: EMAIL, password: PASSWORD } });
  expect(response.ok(), `connexion API refusée (${response.status()})`).toBeTruthy();
  const { access_token } = (await response.json()) as { access_token: string };
  return { Authorization: `Bearer ${access_token}` };
}

async function productId(request: APIRequestContext, headers: Record<string, string>, code: string): Promise<number> {
  const response = await request.get(`${API_URL}/products?search=${code}&page_size=5`, { headers });
  const body = (await response.json()) as { items: { id: number; code: string }[] };
  const product = body.items.find((item) => item.code === code);
  expect(product, `article ${code} absent du seed E2E`).toBeTruthy();
  return product!.id;
}

test("admin : ajustement (dialogue et ligne), filtre stock bas, historique et pagination", async ({ page, request }) => {
  const headers = await apiHeaders(request);
  const stockId = await productId(request, headers, STOCK_PRODUCT);
  const bulkId = await productId(request, headers, BULK_PRODUCT);

  // 1. Connexion par le formulaire, dans un vrai navigateur.
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Mot de passe").fill(PASSWORD);
  await page.locator('form button[type="submit"]').click();
  await expect(page).toHaveURL(/\/dashboard/);

  // 2. Page Stock : niveaux par dépôt.
  await page.getByRole("link", { name: "Stock" }).click();
  await expect(page.getByRole("heading", { name: "Stock" })).toBeVisible();
  await expect(page.getByRole("cell", { name: new RegExp(STOCK_PRODUCT) })).toBeVisible();

  // 3. Filtre « stock bas » : seul l'article sous le seuil reste.
  await page.getByRole("checkbox", { name: "Stock bas" }).click();
  await expect(page.getByRole("cell", { name: new RegExp(STOCK_PRODUCT) })).toBeVisible();
  await expect(page.getByRole("cell", { name: new RegExp(BULK_PRODUCT) })).toHaveCount(0);
  await page.getByRole("checkbox", { name: "Stock bas" }).click();
  await expect(page.getByRole("cell", { name: new RegExp(BULK_PRODUCT) })).toBeVisible();

  // 4. Ajustement depuis le bouton d'en-tête.
  const dialogReference = `E2E-DIALOG-${Date.now()}`;
  await page.getByRole("button", { name: "Ajuster le stock" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Rechercher un article").fill(STOCK_PRODUCT);
  await dialog.getByLabel("Article", { exact: true }).selectOption(String(stockId));
  await dialog.getByLabel("Quantité signée").fill("5");
  await dialog.getByLabel("Motif").fill(dialogReference);
  await dialog.getByRole("button", { name: "Valider l'ajustement" }).click();
  await expect(dialog).toBeHidden();

  // 5. Ajustement depuis une ligne du tableau (article et dépôt préremplis).
  const rowReference = `E2E-ROW-${Date.now()}`;
  await page.getByRole("button", { name: "Ajuster Article E2E stock bas" }).click();
  const rowDialog = page.getByRole("dialog");
  await expect(rowDialog).toBeVisible();
  await expect(rowDialog.getByLabel("Article", { exact: true })).toHaveValue(String(stockId));
  await rowDialog.getByLabel("Quantité signée").fill("2");
  await rowDialog.getByLabel("Motif").fill(rowReference);
  await rowDialog.getByRole("button", { name: "Valider l'ajustement" }).click();
  await expect(rowDialog).toBeHidden();

  // 6. Historique : les deux mouvements sont visibles.
  await page.getByRole("tab", { name: "Mouvements" }).click();
  await page.getByLabel("Rechercher un article").fill(STOCK_PRODUCT);
  await page.getByLabel("Article", { exact: true }).selectOption(String(stockId));
  await expect(page.getByRole("cell", { name: dialogReference })).toBeVisible();
  await expect(page.getByRole("cell", { name: rowReference })).toBeVisible();

  // 7. Pagination serveur : 30 mouvements → 25 puis 5.
  await page.getByLabel("Rechercher un article").fill(BULK_PRODUCT);
  await page.getByLabel("Article", { exact: true }).selectOption(String(bulkId));
  await expect(page.getByText("1–25 sur 30")).toBeVisible();
  await page.getByRole("button", { name: "Page suivante" }).click();
  await expect(page.getByText("26–30 sur 30")).toBeVisible();
});
