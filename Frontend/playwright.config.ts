import { defineConfig, devices } from "@playwright/test";

/**
 * Tests de bout en bout dans un vrai navigateur : c'est le seul moyen de prouver
 * la soumission native d'un formulaire (`<button type="submit">` + touche Entrée),
 * jsdom n'implémentant pas la soumission implicite.
 *
 * L'API est simulée avec `page.route` dans `login.spec.ts`. Les tests de stock
 * tournent contre l'API de test (`api-test`, port 8090, base `casse_pos_test`,
 * rôle `caisse_test`) : jamais la base de développement.
 */
export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  timeout: 30_000,
  expect: { timeout: 5_000 },
  fullyParallel: true,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:3000",
    trace: "off",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      // API de test : base `casse_pos_test`, rôle `caisse_test`, port hôte 8090.
      // Le seed reproductible est rejoué par `e2e/global-setup.ts`.
      command: "docker compose -f ../Backend/docker-compose.yml up -d api-test",
      url: "http://127.0.0.1:8090/health",
      reuseExistingServer: true,
      timeout: 240_000,
    },
    {
      command: "npm run dev -- --port 3000 --strictPort",
      url: "http://127.0.0.1:3000",
      // Jamais de serveur déjà lancé : il pourrait pointer vers l'API de dev.
      reuseExistingServer: false,
      timeout: 90_000,
      env: {
        // Le frontend de test parle à l'API de test, jamais à celle de dev.
        VITE_API_URL: process.env.E2E_API_URL ?? "http://localhost:8090/api/v1",
      },
    },
  ],
});
