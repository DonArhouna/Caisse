import { expect, test, type Page } from "@playwright/test";

const user = {
  id: 1,
  username: null,
  email: "admin@caisse.local",
  phone: null,
  full_name: "Super administrateur",
  avatar_id: null,
  is_active: true,
  is_superuser: true,
  is_locked: false,
  must_change_password: false,
  locale: "fr",
  theme: "light",
  last_login_at: null,
  created_at: "2026-01-01T00:00:00Z",
};

const loginPayload = {
  access_token: "e2e-access-token",
  token_type: "bearer",
  expires_in: 900,
  refresh_expires_in: 604800,
  user,
  context: { company_id: 1, site_id: null },
  roles: [{ id: 1, code: "super_admin", name: "Super administrateur", company_id: 1, site_id: null }],
  permissions: ["dashboard:view", "products:view", "categories:view"],
  contexts: [
    { company_id: 1, company_name: "Société de démonstration", company_code: "DEMO", sites: [] },
  ],
};

const mePayload = {
  user: loginPayload.user,
  context: loginPayload.context,
  roles: loginPayload.roles,
  permissions: loginPayload.permissions,
  contexts: loginPayload.contexts,
};

/** Simule l'API et compte les tentatives de connexion reçues. */
async function stubApi(page: Page): Promise<{ logins: string[] }> {
  const state = { logins: [] as string[] };

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = request.url();
    const json = (body: unknown) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

    if (url.includes("/auth/login")) {
      const payload = request.postDataJSON() as { email?: string };
      state.logins.push(payload.email ?? "");
      return json(loginPayload);
    }
    if (url.includes("/auth/refresh")) {
      return route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Refresh token absent" }),
      });
    }
    if (url.includes("/auth/me")) return json(mePayload);
    return json({});
  });

  return state;
}

// Mot de passe du seed E2E par défaut ; jamais le mot de passe de dev.
const password = process.env.E2E_ADMIN_PASSWORD ?? "E2eAdmin!2026";

async function fillCredentials(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill("admin@caisse.local");
  await page.getByLabel("Mot de passe").fill(password);
}

test("le formulaire utilise un vrai bouton submit", async ({ page }) => {
  await stubApi(page);
  await page.goto("/login");

  const submit = page.locator('form button[type="submit"]');
  await expect(submit).toBeVisible();
  await expect(submit).toHaveText(/Se connecter/);
  // Le bouton est bien dans le <form> (soumission native, pas de onClick isolé).
  await expect(page.locator("form").getByRole("button", { name: /Se connecter/ })).toHaveCount(1);
});

test("la connexion se fait au clic sur le bouton", async ({ page }) => {
  const api = await stubApi(page);
  await fillCredentials(page);

  await page.locator('form button[type="submit"]').click();

  await expect.poll(() => api.logins).toEqual(["admin@caisse.local"]);
  await expect(page).toHaveURL(/\/dashboard/);
});

test("la connexion se fait avec la touche Entrée, sans requestSubmit()", async ({ page }) => {
  const api = await stubApi(page);
  await fillCredentials(page);

  // Aucun requestSubmit() n'est appelé par l'application : la soumission est native.
  await page.evaluate(() => {
    const original = HTMLFormElement.prototype.requestSubmit;
    (window as unknown as { __requestSubmitCalls: number }).__requestSubmitCalls = 0;
    HTMLFormElement.prototype.requestSubmit = function patched(this: HTMLFormElement, ...args: [HTMLElement?]) {
      (window as unknown as { __requestSubmitCalls: number }).__requestSubmitCalls += 1;
      return original.apply(this, args);
    };
  });

  await page.getByLabel("Mot de passe").press("Enter");

  await expect.poll(() => api.logins).toEqual(["admin@caisse.local"]);
  await expect(page).toHaveURL(/\/dashboard/);
  const calls = await page.evaluate(
    () => (window as unknown as { __requestSubmitCalls: number }).__requestSubmitCalls
  );
  expect(calls).toBe(0);
});
