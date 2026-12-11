import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * Achats contre l'API DE TEST (port 8090, base `casse_pos_test`), jamais la dev.
 *
 * Couvre : création d'un BC, envoi, réception partielle puis totale (statut et
 * stock), PDF, filtres de dates, sélecteur de dépôt, suppression d'un
 * fournisseur, association d'un article, onglet Alertes du stock, et un rôle
 * d'achats en lecture seule (aucun bouton d'action, console vide).
 */
const API_URL = process.env.E2E_API_URL ?? "http://localhost:8090/api/v1";
const ADMIN_EMAIL = process.env.E2E_EMAIL ?? "admin@e2e.local";
const ADMIN_PASSWORD = process.env.E2E_PASSWORD ?? "E2eAdmin!2026";
const BUYER_EMAIL = process.env.E2E_BUYER_EMAIL ?? "acheteur@e2e.local";
const BUYER_PASSWORD = process.env.E2E_BUYER_PASSWORD ?? "E2eAcheteur!2026";

test.use({ baseURL: "http://localhost:3000" });
// Les trois scénarios partagent les achats créés : on les joue dans l'ordre.
test.describe.configure({ mode: "serial" });

async function login(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Mot de passe").fill(password);
  await page.locator('form button[type="submit"]').click();
  await expect(page).toHaveURL(/\/dashboard/);
}

async function token(request: APIRequestContext, email: string, password: string): Promise<string> {
  const response = await request.post(`${API_URL}/auth/login`, { data: { email, password } });
  expect(response.ok(), `connexion API refusée (${response.status()})`).toBeTruthy();
  return ((await response.json()) as { access_token: string }).access_token;
}

/** Jeton dont le contexte porte le site E2E : un BC exige un site actif. */
async function siteToken(request: APIRequestContext, email: string, password: string): Promise<string> {
  const response = await request.post(`${API_URL}/auth/login`, { data: { email, password } });
  expect(response.ok(), `connexion API refusée (${response.status()})`).toBeTruthy();
  const body = (await response.json()) as {
    access_token: string;
    contexts: { company_id: number; sites: { id: number }[] }[];
  };
  const company = body.contexts[0];
  const switched = await request.post(`${API_URL}/auth/context`, {
    headers: { Authorization: `Bearer ${body.access_token}` },
    data: { company_id: company.company_id, site_id: company.sites[0].id },
  });
  expect(switched.ok(), switched.status().toString()).toBeTruthy();
  return ((await switched.json()) as { access_token: string }).access_token;
}

/** Sélectionne le site actif dans le menu de contexte (le site porte le dépôt). */
async function selectSite(page: Page) {
  await page.getByRole("button", { name: /Société E2E/ }).click();
  await page.getByRole("menuitem", { name: /Tous les sites/ }).hover();
  const switched = page.waitForResponse((response) => response.url().includes("/auth/context") && response.ok());
  await page.getByRole("menuitemcheckbox", { name: /Site E2E/ }).click();
  await switched;
  // Le changement recharge l'application : le tableau de bord affiche le site actif.
  await expect(page.getByText("Site E2E", { exact: true }).first()).toBeVisible({ timeout: 15_000 });
}

async function createSupplier(request: APIRequestContext, headers: Record<string, string>, code: string) {
  const response = await request.post(`${API_URL}/suppliers`, {
    headers,
    data: { code, name: `Fournisseur ${code}` },
  });
  expect(response.ok(), response.status().toString()).toBeTruthy();
  return (await response.json()) as { id: number; name: string };
}

async function createProduct(request: APIRequestContext, headers: Record<string, string>, stamp: number) {
  const code = `E2E-BCP-${stamp}`;
  const name = `Article BC ${stamp}`;
  const response = await request.post(`${API_URL}/products`, {
    headers,
    data: { code, name, purchase_price: 1000, sale_price: 2000 },
  });
  expect(response.ok(), response.status().toString()).toBeTruthy();
  const body = (await response.json()) as { id: number };
  return { id: body.id, code, name };
}

async function productId(request: APIRequestContext, headers: Record<string, string>, code: string) {
  const response = await request.get(`${API_URL}/products?search=${code}`, { headers });
  expect(response.ok()).toBeTruthy();
  const body = (await response.json()) as { items: { id: number; code: string }[] };
  return body.items.find((item) => item.code === code)?.id ?? null;
}

test("admin : BC, envoi, réceptions partielle et totale, PDF, filtres", async ({ page, request }) => {
  const stamp = Date.now();
  const authToken = await siteToken(request, ADMIN_EMAIL, ADMIN_PASSWORD);
  const headers = { Authorization: `Bearer ${authToken}` };
  await createSupplier(request, headers, `E2E-BC-${stamp}`);
  // Article dédié : son stock ne subit que les réceptions de ce test.
  const product = await createProduct(request, headers, stamp);

  await login(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  await selectSite(page);
  await page.getByRole("link", { name: "Bons de commande" }).click();
  await expect(page.getByRole("heading", { name: "Bons de commande" })).toBeVisible();

  // 1. Création d'un brouillon avec une ligne.
  await page.getByRole("button", { name: "Nouveau bon de commande" }).click();
  const form = page.getByRole("dialog");
  await expect(form).toBeVisible();
  await form.getByLabel("Fournisseur").selectOption({ label: `E2E-BC-${stamp} — Fournisseur E2E-BC-${stamp}` });
  await form.getByLabel("Dépôt").selectOption({ label: "Dépôt E2E" });
  await form.getByLabel("Article ligne 1").selectOption({ label: `${product.code} — ${product.name}` });
  await form.getByLabel("Quantité ligne 1").fill("5");
  await form.getByLabel("Prix unitaire ligne 1").fill("1000");
  await form.getByLabel("TVA ligne 1").fill("18");
  await expect(form.getByText(/Total TTC/)).toBeVisible();
  await form.getByRole("button", { name: "Enregistrer" }).click();
  await expect(form).toBeHidden();

  // 2. Ouverture de la fiche : brouillon, puis envoi.
  await page.getByRole("button", { name: /^Ouvrir BC-/ }).first().click();
  const detail = page.getByRole("dialog");
  await expect(detail.getByText("Brouillon", { exact: true })).toBeVisible();
  await detail.getByRole("button", { name: "Envoyer" }).click();
  await expect(detail.getByText("Envoyé", { exact: true })).toBeVisible();

  // 3. Réception partielle : 2 sur 5, dépôt du site actif choisi explicitement.
  await detail.getByRole("button", { name: "Réceptionner" }).click();
  const receipt = page.getByRole("dialog");
  await expect(receipt.getByRole("heading", { name: /Réceptionner/ })).toBeVisible();
  await receipt.getByLabel("Dépôt de réception").selectOption({ label: "Dépôt E2E" });
  await receipt.getByLabel(`Reçu ${product.code}`).fill("2");
  await receipt.getByRole("button", { name: "Valider la réception" }).click();
  await expect(receipt).toBeHidden();

  await page.getByRole("button", { name: /^Ouvrir BC-/ }).first().click();
  const detail2 = page.getByRole("dialog");
  await expect(detail2.getByText("Partiellement reçu", { exact: true })).toBeVisible();
  await expect(detail2.getByRole("row", { name: new RegExp(product.code) })).toBeVisible();

  // 4. Réception totale (le restant est prérempli) : statut « Reçu ».
  await detail2.getByRole("button", { name: "Réceptionner" }).click();
  const receipt2 = page.getByRole("dialog");
  await expect(receipt2.getByLabel(`Reçu ${product.code}`)).toHaveValue("3");
  await receipt2.getByRole("button", { name: "Valider la réception" }).click();
  await expect(receipt2).toBeHidden();
  await page.getByRole("button", { name: /^Ouvrir BC-/ }).first().click();
  const detail3 = page.getByRole("dialog");
  await expect(detail3.getByText("Reçu", { exact: true }).first()).toBeVisible();

  // 5. Export PDF réel (téléchargement navigateur).
  const downloadPromise = page.waitForEvent("download");
  await detail3.getByRole("button", { name: "Exporter en PDF" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/^BC-.*\.pdf$/);
  await page.keyboard.press("Escape");

  // 6. Stock mis à jour par les deux réceptions (2 + 3 = 5).
  const levels = await request.get(`${API_URL}/stock/levels?search=${product.code}`, { headers });
  expect(levels.ok()).toBeTruthy();
  const levelBody = (await levels.json()) as { items: { product_code: string; quantity: string | number }[] };
  const level = levelBody.items.find((item) => item.product_code === product.code);
  expect(Number(level?.quantity)).toBe(5);

  // 7. Filtres de dates : aujourd'hui inclut le BC, demain l'exclut.
  const today = new Date().toISOString().slice(0, 10);
  const tomorrow = new Date(Date.now() + 86_400_000).toISOString().slice(0, 10);
  await page.getByLabel("Du", { exact: true }).fill(today);
  await expect(page.getByRole("button", { name: /^Ouvrir BC-/ }).first()).toBeVisible();
  await page.getByLabel("Du", { exact: true }).fill(tomorrow);
  await expect(page.getByText("Aucun bon de commande")).toBeVisible();
  await page.getByLabel("Du", { exact: true }).fill("");

  // 8. Les réceptions validées apparaissent dans l'onglet Réceptions.
  await page.getByRole("tab", { name: "Réceptions" }).click();
  await expect(page.getByRole("cell", { name: /^RC-/ }).first()).toBeVisible();
  await expect(page.getByText("Validée").first()).toBeVisible();
});

test("admin : suppression fournisseur, association article, alertes de stock", async ({ page, request }) => {
  const stamp = Date.now();
  const authToken = await token(request, ADMIN_EMAIL, ADMIN_PASSWORD);
  const headers = { Authorization: `Bearer ${authToken}` };
  const removable = await createSupplier(request, headers, `E2E-DEL-${stamp}`);
  const linked = await createSupplier(request, headers, `E2E-LINK-${stamp}`);

  await login(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  await page.getByRole("link", { name: "Fournisseurs" }).click();
  await expect(page.getByRole("heading", { name: "Fournisseurs", exact: true })).toBeVisible();

  // 1. Suppression par l'interface (confirmation native acceptée).
  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByLabel("Recherche").fill(removable.name);
  await expect(page.getByRole("cell", { name: `E2E-DEL-${stamp}`, exact: true })).toBeVisible();
  await page.getByRole("button", { name: `Supprimer ${removable.name}` }).click();
  await expect(page.getByText("Aucun fournisseur trouvé")).toBeVisible();

  // 2. Association d'un article depuis la fiche.
  await page.getByLabel("Recherche").fill(`E2E-LINK-${stamp}`);
  await page.getByRole("link", { name: linked.name, exact: true }).click();
  await expect(page.getByRole("heading", { name: linked.name })).toBeVisible();
  await page.getByRole("tab", { name: "Articles" }).click();
  await page.getByRole("button", { name: "Associer un article" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Rechercher un article").fill("E2E-STOCK");
  await expect(dialog.getByLabel("Article", { exact: true }).locator("option").filter({ hasText: "E2E-STOCK" })).toHaveCount(1);
  await dialog.getByLabel("Article", { exact: true }).selectOption({ label: "E2E-STOCK — Article E2E stock bas" });
  await dialog.getByLabel("Prix d'achat").fill("4500");
  await dialog.getByRole("button", { name: "Associer" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("cell", { name: /^Article E2E stock bas/ }).first()).toBeVisible();

  // 3. Onglet Alertes du stock : E2E-STOCK est sous son seuil.
  await page.getByRole("link", { name: "Stock" }).click();
  await page.getByRole("tab", { name: "Alertes" }).click();
  await expect(page.getByText("E2E-STOCK").first()).toBeVisible();
});

test("acheteur : aucun bouton d'action, lecture seule, console vide", async ({ page, request }) => {
  const stamp = Date.now();
  const adminToken = await siteToken(request, ADMIN_EMAIL, ADMIN_PASSWORD);
  const adminHeaders = { Authorization: `Bearer ${adminToken}` };
  const supplier = await createSupplier(request, adminHeaders, `E2E-READ-${stamp}`);
  const stockProduct = await productId(request, adminHeaders, "E2E-STOCK");
  expect(stockProduct).not.toBeNull();
  const created = await request.post(`${API_URL}/purchase-orders`, {
    headers: adminHeaders,
    data: {
      supplier_id: supplier.id,
      warehouse_id: (await request.get(`${API_URL}/warehouses`, { headers: adminHeaders }).then((r) => r.json()))?.[0]
        ?.id,
      lines: [{ product_id: stockProduct, quantity: "1", unit_price: "1000", tax_rate: "0" }],
    },
  });
  expect(created.ok(), created.status().toString()).toBeTruthy();
  const order = (await created.json()) as { code: string };

  await login(page, BUYER_EMAIL, BUYER_PASSWORD);
  await selectSite(page);
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));

  await page.getByRole("link", { name: "Bons de commande" }).click();
  await expect(page.getByRole("heading", { name: "Bons de commande" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Nouveau bon de commande" })).toHaveCount(0);

  await page.getByLabel("Recherche").fill(order.code);
  await page.getByRole("button", { name: `Ouvrir ${order.code}` }).click();
  const detail = page.getByRole("dialog");
  await expect(detail.getByText("Brouillon", { exact: true })).toBeVisible();
  await expect(detail.getByRole("button", { name: "Envoyer" })).toHaveCount(0);
  await expect(detail.getByRole("button", { name: "Réceptionner" })).toHaveCount(0);
  await expect(detail.getByRole("button", { name: "Annuler le bon" })).toHaveCount(0);
  await expect(detail.getByRole("button", { name: "Modifier" })).toHaveCount(0);
  await expect(detail.getByRole("button", { name: "Exporter en PDF" })).toBeVisible();

  expect(errors).toEqual([]);
});
