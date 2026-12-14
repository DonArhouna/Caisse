import { expect, test, type APIRequestContext } from "@playwright/test";

/**
 * Pages Clients contre l'API DE TEST (port 8090, base `casse_pos_test`), jamais
 * la base de développement.
 *
 * - admin E2E : création d'un client, créance à crédit, encaissement partiel
 *   avec affectation, relevé visible ;
 * - caissier E2E (`customers:view` + `customers:create`, sans
 *   `customers:view_balances`) : aucun solde demandé ni affiché, aucune erreur
 *   console, client de passage protégé (UI et API).
 */
const API_URL = process.env.E2E_API_URL ?? "http://127.0.0.1:8090/api/v1";
const ADMIN_EMAIL = process.env.E2E_EMAIL ?? "admin@e2e.local";
const ADMIN_PASSWORD = process.env.E2E_PASSWORD ?? "E2eAdmin!2026";
const CASHIER_EMAIL = process.env.E2E_CASHIER_EMAIL ?? "caissier@e2e.local";
const CASHIER_PASSWORD = process.env.E2E_CASHIER_PASSWORD ?? "E2eCaissier!2026";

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

/** Jeton avec un site actif : les factures exigent un `site_id` non nul. */
async function siteToken(request: APIRequestContext, email: string, password: string): Promise<string> {
  const accessToken = await token(request, email, password);
  const headers = { Authorization: `Bearer ${accessToken}` };
  const me = await request.get(`${API_URL}/auth/me`, { headers });
  const body = (await me.json()) as {
    contexts: { company_id: number; sites: { id: number }[] }[];
  };
  const context = body.contexts[0];
  if (!context) return accessToken;
  const switched = await request.post(`${API_URL}/auth/context`, {
    headers,
    data: { company_id: context.company_id, site_id: context.sites[0]?.id ?? null },
  });
  if (!switched.ok()) return accessToken;
  return ((await switched.json()) as { access_token: string }).access_token;
}

test("admin : création, encaissement partiel affecté et relevé", async ({ page, request }) => {
  const stamp = Date.now();
  const code = `E2E-CLI-${stamp}`;
  const name = `Client E2E ${stamp}`;

  await login(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  await page.getByRole("link", { name: "Clients" }).click();
  await expect(page.getByRole("heading", { name: "Clients", exact: true })).toBeVisible();

  // 1. Création par le dialogue.
  await page.getByRole("button", { name: "Nouveau client" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Code", { exact: true }).fill(code);
  await dialog.getByLabel("Nom").fill(name);
  await dialog.getByLabel("Email").fill(`client${stamp}@e2e.local`);
  await dialog.getByLabel("Plafond de crédit").fill("5000");
  await dialog.getByRole("button", { name: "Enregistrer" }).click();
  await expect(dialog).toBeHidden();

  // 2. Recherche serveur.
  await page.getByLabel("Recherche").fill(code);
  await expect(page.getByRole("cell", { name: code })).toBeVisible();
  await expect(page.getByRole("row", { name: new RegExp(name) })).toHaveCount(1);

  // 3. Créance à crédit via l'API (l'écran de vente viendra en phase 7).
  const accessToken = await siteToken(request, ADMIN_EMAIL, ADMIN_PASSWORD);
  const headers = { Authorization: `Bearer ${accessToken}` };
  const list = await request.get(`${API_URL}/customers?search=${encodeURIComponent(code)}`, { headers });
  expect(list.ok()).toBeTruthy();
  const listBody = (await list.json()) as { items: { id: number }[] };
  const customerId = listBody.items[0]?.id;
  expect(customerId).toBeTruthy();
  const receivable = await request.post(`${API_URL}/customers/${customerId}/receivables`, {
    headers,
    data: { amount: "1000" },
  });
  expect(receivable.status()).toBe(201);
  const invoiceCode = ((await receivable.json()) as { code: string }).code;

  // 4. Fiche : la facture apparaît.
  await page.getByRole("link", { name, exact: true }).click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  await page.getByRole("tab", { name: "Factures" }).click();
  await expect(page.getByRole("cell", { name: invoiceCode, exact: true })).toBeVisible();

  // 5. Encaissement partiel affecté à la facture.
  await page.getByRole("button", { name: "Encaisser" }).click();
  const payment = page.getByRole("dialog");
  await expect(payment).toBeVisible();
  await payment.getByLabel("Montant reçu").fill("400");
  await payment.getByLabel(`Affecter ${invoiceCode}`).fill("400");
  await payment.getByRole("button", { name: "Encaisser" }).click();
  await expect(payment).toBeHidden();

  // 6. Surpaiement refusé : le message du backend s'affiche dans le dialogue.
  await page.getByRole("button", { name: "Encaisser" }).click();
  await expect(payment).toBeVisible();
  await payment.getByLabel("Montant reçu").fill("700");
  await payment.getByLabel(`Affecter ${invoiceCode}`).fill("700");
  await payment.getByRole("button", { name: "Encaisser" }).click();
  await expect(payment.getByText(/dépasse le restant dû/i)).toBeVisible();
  await expect(payment).toBeVisible();
  await payment.getByRole("button", { name: "Annuler" }).click();
  await expect(payment).toBeHidden();

  // 7. Relevé visible (permission `customers:view_balances`).
  await page.getByRole("tab", { name: "Relevé" }).click();
  await expect(page.getByText("Total facturé")).toBeVisible();
  await expect(page.getByRole("cell", { name: "Paiement" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "400 FCFA", exact: true }).first()).toBeVisible();
  await expect(page.getByRole("cell", { name: "600 FCFA", exact: true }).first()).toBeVisible();
});

test("caissier : pas de soldes, aucune erreur console, client de passage protégé", async ({
  page,
  request,
}) => {
  await login(page, CASHIER_EMAIL, CASHIER_PASSWORD);

  // Les erreurs ne sont collectées qu'à partir des pages Clients.
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));

  await page.getByRole("link", { name: "Clients" }).click();
  await expect(page.getByRole("heading", { name: "Clients", exact: true })).toBeVisible();

  // Aucune colonne de solde : la permission `customers:view_balances` manque.
  await expect(page.getByRole("columnheader", { name: "Solde" })).toHaveCount(0);
  // Le caissier peut créer un client.
  await expect(page.getByRole("button", { name: "Nouveau client" })).toBeVisible();

  // Client de passage : fiche sans onglets de soldes, sans actions.
  await page.getByLabel("Recherche").fill("PASSAGE");
  await page.getByRole("link", { name: "Client de passage", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Client de passage", exact: true })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Factures" })).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "Paiements" })).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "Relevé" })).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "Balance âgée" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Encaisser" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Modifier" })).toHaveCount(0);
  await expect(page.getByText(/client de passage est protégé/i)).toBeVisible();

  // L'API refuse aussi la modification et la suppression (400), pas seulement l'UI.
  const adminToken = await siteToken(request, ADMIN_EMAIL, ADMIN_PASSWORD);
  const headers = { Authorization: `Bearer ${adminToken}` };
  const passage = await request.get(`${API_URL}/customers?search=PASSAGE`, { headers });
  const passageId = ((await passage.json()) as { items: { id: number }[] }).items[0]?.id;
  expect(passageId).toBeTruthy();
  const patched = await request.patch(`${API_URL}/customers/${passageId}`, {
    headers,
    data: { name: "Autre nom" },
  });
  expect(patched.status()).toBe(400);
  const deleted = await request.delete(`${API_URL}/customers/${passageId}`, { headers });
  expect(deleted.status()).toBe(400);

  expect(errors).toEqual([]);
});

test("liste clients : la pagination serveur affiche la page 2", async ({ page, request }) => {
  const stamp = Date.now();
  const accessToken = await siteToken(request, ADMIN_EMAIL, ADMIN_PASSWORD);
  const headers = { Authorization: `Bearer ${accessToken}` };
  // 26 clients : deux pages de 25.
  for (let index = 1; index <= 26; index += 1) {
    const created = await request.post(`${API_URL}/customers`, {
      headers,
      data: { code: `PAGE-${stamp}-${index}`, name: `Client pagination ${stamp} ${index}` },
    });
    expect(created.status()).toBe(201);
  }

  await login(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  await page.getByRole("link", { name: "Clients" }).click();
  await expect(page.getByRole("heading", { name: "Clients", exact: true })).toBeVisible();
  await expect(page.getByText(/Page 1 \//)).toBeVisible();

  await page.getByRole("button", { name: "Page suivante" }).click();
  await expect(page.getByText(/Page 2 \//)).toBeVisible();
  await expect(page.getByRole("button", { name: "Page précédente" })).toBeEnabled();
  await expect(page.getByRole("row", { name: /Client pagination/ }).first()).toBeVisible();
});
