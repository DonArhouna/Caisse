import { expect, test, type APIRequestContext } from "@playwright/test";

/**
 * Pages Fournisseurs contre l'API DE TEST (port 8090, base `casse_pos_test`),
 * jamais la base de développement. Aucun `page.route` : vrai backend, vraie base.
 *
 * - admin E2E (toutes les permissions) : création, contact, fiche, balance âgée ;
 * - comptable E2E (`suppliers:view` seulement) : pas de bouton de création,
 *   API en 403, aucune erreur console.
 */
const API_URL = process.env.E2E_API_URL ?? "http://127.0.0.1:8090/api/v1";
const ADMIN_EMAIL = process.env.E2E_EMAIL ?? "admin@e2e.local";
const ADMIN_PASSWORD = process.env.E2E_PASSWORD ?? "E2eAdmin!2026";
const ACCOUNTANT_EMAIL = process.env.E2E_ACCOUNTANT_EMAIL ?? "comptable@e2e.local";
const ACCOUNTANT_PASSWORD = process.env.E2E_ACCOUNTANT_PASSWORD ?? "E2eComptable!2026";

test.use({ baseURL: "http://localhost:3000" });

async function login(page: import("@playwright/test").Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Mot de passe").fill(password);
  await page.locator('form button[type="submit"]').click();
  await expect(page).toHaveURL(/\/dashboard/);
}

async function token(request: APIRequestContext, email: string, password: string): Promise<string> {
  const response = await request.post(`${API_URL}/auth/login`, { data: { email, password } });
  expect(response.ok(), `connexion API refusée (${response.status()})`).toBeTruthy();
  const body = (await response.json()) as { access_token: string };
  return body.access_token;
}

test("admin : création, contact, fiche et balance âgée", async ({ page }) => {
  const stamp = Date.now();
  const code = `E2E-FOUR-${stamp}`;
  const name = `Fournisseur E2E ${stamp}`;
  const contactName = `Contact E2E ${stamp}`;

  await login(page, ADMIN_EMAIL, ADMIN_PASSWORD);

  await page.getByRole("link", { name: "Fournisseurs" }).click();
  await expect(page.getByRole("heading", { name: "Fournisseurs", exact: true })).toBeVisible();

  // 1. Création par le dialogue.
  await page.getByRole("button", { name: "Nouveau fournisseur" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Code").fill(code);
  await dialog.getByLabel("Nom").fill(name);
  await dialog.getByLabel("Email").fill(`fournisseur${stamp}@e2e.local`);
  await dialog.getByRole("button", { name: "Enregistrer" }).click();
  await expect(dialog).toBeHidden();

  // 2. Recherche serveur : le fournisseur est le seul résultat.
  await page.getByLabel("Recherche").fill(code);
  await expect(page.getByRole("cell", { name: code })).toBeVisible();
  await expect(page.getByRole("row", { name: new RegExp(name) })).toHaveCount(1);

  // 3. Ouverture de la fiche.
  await page.getByRole("link", { name, exact: true }).click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  await expect(page.getByText(code, { exact: true })).toBeVisible();

  // 4. Ajout d'un contact (la liste complète est renvoyée à l'API).
  await page.getByRole("tab", { name: "Contacts" }).click();
  await page.getByRole("button", { name: "Ajouter un contact" }).click();
  const contactDialog = page.getByRole("dialog");
  await expect(contactDialog).toBeVisible();
  await contactDialog.getByLabel("Nom").fill(contactName);
  await contactDialog.getByLabel("Email").fill(`contact${stamp}@e2e.local`);
  await contactDialog.getByRole("button", { name: "Ajouter" }).click();
  await expect(contactDialog).toBeHidden();
  await expect(page.getByRole("cell", { name: contactName, exact: true })).toBeVisible();

  // 5. Balance âgée de la fiche : 5 tranches + total.
  await page.getByRole("tab", { name: "Balance âgée" }).click();
  await expect(page.getByRole("columnheader", { name: "Non échu" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "+90 j" })).toBeVisible();
  await expect(page.getByRole("row", { name: new RegExp(name) })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Totaux" })).toBeVisible();

  // 6. Balance âgée globale (totaux et export disponibles).
  await page.getByRole("link", { name: "Fournisseurs" }).click();
  await page.getByRole("link", { name: "Balance âgée" }).click();
  await expect(page.getByRole("heading", { name: "Balance âgée fournisseurs" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Exporter en CSV" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Totaux" })).toBeVisible();
});

test("comptable : pas de création, 403 côté API, aucune erreur console", async ({ page, request }) => {
  await login(page, ACCOUNTANT_EMAIL, ACCOUNTANT_PASSWORD);

  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));

  await page.getByRole("link", { name: "Fournisseurs" }).click();
  await expect(page.getByRole("heading", { name: "Fournisseurs", exact: true })).toBeVisible();

  // Aucun bouton de création ni d'édition.
  await expect(page.getByRole("button", { name: "Nouveau fournisseur" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Modifier / })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Supprimer / })).toHaveCount(0);

  // Les 403 sont bien renvoyés par l'API, pas seulement masqués dans l'UI.
  const accessToken = await token(request, ACCOUNTANT_EMAIL, ACCOUNTANT_PASSWORD);
  const headers = { Authorization: `Bearer ${accessToken}` };
  const created = await request.post(`${API_URL}/suppliers`, {
    headers,
    data: { code: `E2E-DENIED-${Date.now()}`, name: "Refusé" },
  });
  expect(created.status()).toBe(403);
  const patched = await request.patch(`${API_URL}/suppliers/1`, { headers, data: { name: "Refusé" } });
  expect(patched.status()).toBe(403);

  expect(errors).toEqual([]);
});
