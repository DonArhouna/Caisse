import { execFileSync } from "node:child_process";

/**
 * Avant chaque exécution : démarre l'API de test si besoin, puis rejoue le seed
 * reproductible (`Backend/scripts/seed_e2e.py`). Les tests partent donc toujours
 * du même jeu de données, sur la base `casse_pos_test` — jamais la base de dev.
 */
export default function globalSetup() {
  const compose = ["compose", "-f", "../Backend/docker-compose.yml"];
  execFileSync("docker", [...compose, "up", "-d", "api-test"], { stdio: "inherit" });
  execFileSync("docker", [...compose, "exec", "-T", "api-test", "python", "-m", "scripts.seed_e2e"], {
    stdio: "inherit",
  });
}
