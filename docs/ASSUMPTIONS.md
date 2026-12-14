# Hypothèses et choix d'architecture

Document vivant : chaque choix structurant du projet y est tracé avec ses risques.
Dernière mise à jour : Phase 2 (catalogue).

## 1. Jetons d'authentification

### Choix retenu (Phase 2)

| Jeton | Emplacement | Durée | Détail |
|---|---|---|---|
| **Access token** (JWT HS256) | **mémoire JavaScript uniquement** (store Zustand non persisté) | 15 min | Porte `sub`, `company_id`, `site_id`. Perdu au rechargement de page : l'application rejoue `POST /auth/refresh` au démarrage. |
| **Refresh token** (secret opaque, 48 octets) | **cookie `HttpOnly` + `SameSite=Lax`**, `Path=/api/v1/auth` | 7 jours | Stocké **haché** (SHA-256 + `SECRET_KEY`) en base, rotation à chaque usage, `family_id` pour la révocation de chaîne. |

Conséquences :

- Aucun jeton n'est écrit dans `localStorage` / `sessionStorage` : une faille XSS ne
  peut pas exfiltrer le refresh token, et l'access token n'est pas relisible après
  coup. Risque résiduel : un XSS **actif** peut agir avec l'access token courant
  pendant sa durée de vie (15 min), comme toute application SPA.
- `SameSite=Lax` empêche l'envoi du cookie sur une requête POST intersite : le
  `POST /auth/refresh` est donc protégé du CSRF simple. Si le déploiement devient
  multi-domaine (API et front sur des sites différents), il faudra passer à
  `SameSite=None; Secure` **et** ajouter un jeton anti-CSRF (double soumission).
- `REFRESH_COOKIE_SECURE=false` par défaut pour le développement HTTP local.
  **Obligatoire en production** (`REFRESH_COOKIE_SECURE=true`), sinon le cookie
  voyage en clair.
- Les clients hors navigateur (CLI, tests) peuvent encore fournir le refresh token
  dans le corps de `POST /auth/refresh` / `POST /auth/logout` ; le cookie reste
  prioritaire.
- Le changement de mot de passe révoque toutes les familles de refresh tokens de
  l'utilisateur et efface le cookie (`/auth/change-password`).

### Alternatives écartées

- Refresh token en `localStorage` (Phase 1) : plus simple mais exposé à toute XSS et
  impossible à révoquer côté navigateur.
- `SameSite=Strict` : casse le retour depuis un lien externe (l'utilisateur arrive
  déconnecté), gain de sécurité marginal par rapport à `Lax` ici.

## 2. Rate limiting du login

- Compteur **Redis** (`INCR` + `EXPIRE`, fenêtre fixe de 60 s), clé
  `rate:login:<ip>:<email>`, quota `LOGIN_RATE_LIMIT_ATTEMPTS` (10 par défaut).
- Partagé entre tous les workers/instances : c'est la raison du passage de la
  mémoire au Redis exigée en préambule de Phase 2.
- Redis indisponible → **repli mémoire** (mono-processus) avec un log d'avertissement :
  disponibilité prioritaire sur le quota partagé, jamais de blocage du login.
- L'IP vient de `X-Forwarded-For` (premier saut) puis de la socket. Derrière un
  proxy non maîtrisé, cet en-tête est usurpable : à ne considérer comme fiable
  qu'avec un reverse-proxy de confiance.

## 3. Permissions et isolation multi-société

- Les permissions sont **relues à chaque requête** : `get_current_context()`
  recharge l'utilisateur puis exécute une requête SQL sur `user_roles` ×
  `role_permissions` × `permissions`. Une modification de rôle ou de permission est
  donc effective **immédiatement** (pas de cache, pas d'attente d'expiration de
  jeton). Coût : 2 requêtes par appel API — acceptable à cette échelle, à cacher
  (Redis, TTL court, invalidé à l'écriture) si la charge l'exige.
- `app.repositories.base.apply_tenant_scope()` est **obligatoire** et appliqué par
  `BaseRepository` : toute liste/lecture est filtrée par `company_id` (et
  `site_id` si demandé). Un modèle sans colonne `company_id` et sans prédicat de
  rattachement explicite lève `TenantScopeError` : impossible d'ajouter une table
  globale sans le décider.
  - Cas particulier : `users` (table globale) → rattachement via `user_roles.company_id`.
  - Cas particulier : `roles` (rôles système `company_id IS NULL` + rôles société) →
    prédicat `scope_for_roles()`.
- Un utilisateur **sans société active** non super-admin ne voit rien (liste vide),
  jamais les données d'une autre société.

## 4. Garde-fous d'administration

- Un **rôle système** (`is_system=true`, `company_id NULL`) ne peut être ni supprimé,
  ni désactivé : la suppression renvoie 400.
- Le **dernier super-administrateur actif** ne peut être ni supprimé, ni désactivé,
  ni verrouillé (400). L'installation reste toujours administrable.

## 5. Mot de passe oublié

- Réponse HTTP **identique** (même statut, même corps) que l'email existe ou non :
  `« Si un compte existe, un lien de réinitialisation a été envoyé. »`
- Le jeton n'est **jamais** renvoyé par l'API. Hors production, il est écrit dans
  les logs applicatifs (`INFO`) pour permettre un test manuel.
- Aucun service d'emailing n'est branché à ce stade (le jeton n'est donc pas
  envoyé) : point ouvert pour la phase « notifications ».

## 6. Catalogue (Phase 2)

- **Montants en `Numeric`** (`Numeric(14, 2)` pour les prix, `Numeric(14, 3)` pour
  les quantités), jamais de `float` en base. L'arrondi d'affichage suit
  `currencies.decimals` de la devise de la société.
- **Images** : validation par *magic bytes* + ré-encodage Pillow (EXIF supprimé,
  redimensionnement, miniature), noms de fichiers UUID, stockage derrière
  `StorageBackend` (locale aujourd'hui, S3 demain), servies avec
  `Cache-Control: public, max-age=31536000, immutable`.
- **Codes-barres** : EAN-13 interne = préfixe société (`companies.barcode_prefix`,
  1–7 chiffres) + séquence atomique (`UPDATE ... RETURNING` sur
  `companies.barcode_sequence`) + chiffre de contrôle calculé. Un code saisi
  manuellement est validé (format + chiffre de contrôle) et unique par société
  (index unique partiel `company_id, barcode`).
- **Étiquettes** : PDF ReportLab, planche configurable (colonnes/lignes/marges).
  Au-delà de `LABELS_ASYNC_THRESHOLD` étiquettes, la génération est déléguée à arq
  (202 + `job_id`) pour ne pas bloquer la requête HTTP.
- **Import/export** : CSV et Excel (openpyxl), rapport d'erreurs **ligne par ligne** ;
  l'import est transactionnel (aucune écriture si une ligne est invalide, sauf mode
  « partiel » explicitement demandé).

## 7. Cookie de refresh et déploiement (contrainte SameSite)

Le refresh token est posé en cookie `HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth`,
`Secure` piloté par `REFRESH_COOKIE_SECURE` (obligatoire en production).

**Contrainte de déploiement : le front et l'API doivent être servis sur le même site.**

- `SameSite=Lax` (et *a fortiori* `Strict`) empêche l'envoi du cookie sur une
  requête **cross-site**. Si le front est sur `https://app.exemple.com` et l'API
  sur `https://api-autre-domaine.com`, le navigateur ne joindra jamais le cookie
  de refresh : la session ne survivra pas au rechargement de page.
- Deux déploiements sont valides :
  1. **même origine** (recommandé) : reverse proxy servant `/` (front) et `/api`
     (API) sous le même host — aucun réglage CORS nécessaire ;
  2. **sous-domaines d'un même site** (`app.exemple.com` + `api.exemple.com`) :
     même *site* registrable, donc `SameSite=Lax` fonctionne, mais il faut
     `ALLOWED_ORIGINS` côté API **et** `credentials: "include"` côté client.
- Deux domaines enregistrés distincts imposeraient `SameSite=None; Secure`, donc
  des cookies tiers : soumis au blocage des navigateurs, **non retenu** ici.
- **Nom d'hôte :** le front et l'API doivent partager le **même nom d'hôte**
  (`app.exemple.com` pour le front et pour `/api`, ou `localhost` en
  développement). Un cookie posé par `localhost` n'est pas envoyé à
  `127.0.0.1`, même sur la même machine : le rafraîchissement de session échoue
  et l'utilisateur est renvoyé au login. Les tests Playwright fixent donc
  `VITE_API_URL` sur `http://localhost:8090/api/v1`.
- `REFRESH_COOKIE_SECURE=true` est indispensable en production : sans HTTPS, un
  cookie `Secure` n'est pas stocké et la session est perdue.
- Le jeton reste hors de portée du JavaScript (`HttpOnly`) : une XSS ne peut pas
  l'exfiltrer ; elle peut en revanche agir à la place de l'utilisateur, d'où la
  politique CSP à mettre en place au déploiement (hors périmètre backend).

## 8. Images : refus du SVG, bombes de pixels, isolation

- **SVG explicitement refusé** (400, message dédié), y compris renommé en `.png` :
  un SVG est un document exécutable ; servi depuis notre origine, il permettrait
  une XSS stockée.
- `Image.MAX_IMAGE_PIXELS` vaut `IMAGE_MAX_PIXELS` (40 Mpx par défaut) : une
  image « bombe » (très grande résolution, petit fichier) est rejetée avant
  décodage.
- Deux voies de service :
  - `/media/{clé}` : public, `Cache-Control: immutable`, clés **UUID non
    devinables** (balises `<img>`) ;
  - `/products/{id}/image` : **authentifiée et filtrée par société**, 404 pour
    une autre société même avec l'identifiant exact (test d'isolation dédié).

## 9. Exports / imports tabulaires

- **Injection de formule CSV** : toute cellule exportée commençant par `=`, `+`,
  `-`, `@`, tabulation ou retour chariot est préfixée d'une apostrophe (`'=1+1`),
  y compris dans l'export Excel.
- **Imports bornés** : taille maximale (`MAX_UPLOAD_SIZE_MB`) et nombre de lignes
  (`IMPORT_MAX_ROWS`, 5 000 par défaut) vérifiés **pendant** l'itération, jamais
  après un chargement intégral.

## 10. Jobs d'arrière-plan

- Une ligne `background_jobs` par tâche : `queued → running → done | failed`,
  propriétaire, société, fichier résultat dans le `StorageBackend`.
- PDF téléchargeable `JOBS_TTL_HOURS` (24 h) après la fin, puis `410 Gone`.
  Le worker tourne dans un service dédié (`worker`, arq).
- `GET /jobs/{id}` n'est visible que du **demandeur** (ou super-utilisateur de la
  même société) : un autre utilisateur reçoit 404, sans révéler l'existence du job.

## 11. Stock et achats fournisseurs (Phase 3)

### Stock par dépôt et CMUP

- La quantité n'existe que par **(article, dépôt)** (`stock_levels`), plus une
  société et un site. Il n'y a plus de table `stocks` : la migration phase 3
  la supprime et `alembic check` / le diff de schéma (voir `scripts/schema_diff.py`)
  échouent si l'écart revient.
- Tout mouvement passe par `app.services.stock.apply_movement()`, qui verrouille le
  niveau (`SELECT ... FOR UPDATE`), le crée si nécessaire (`INSERT ... ON CONFLICT
  DO NOTHING`) et écrit **en même temps** une ligne dans `stock_movements`.
- `stock_movements` est **immuable au niveau base** : un trigger `BEFORE UPDATE OR
  DELETE` lève une exception. L'historique ne peut donc pas être réécrit, même par
  un bug applicatif. Les tests qui nettoient ne peuvent pas `DELETE` le journal ;
  ils s'appuient sur le rollback de la fixture (tests à transaction) ou sur
  `TRUNCATE` (test de concurrence, qui commit de vraies transactions).
- Les quantités sont `Numeric(14,3)` et le CMUP `Numeric(14,4)` (les moyennes
  s'éloignent d'un flottant sur longues chaînes d'entrées/sorties).
- `stock_movements.value` est **signé** (une sortie est négative) ; c'est la
  valeur unitaire (coût) × quantité signée. Les tableaux de bord en dérivent
  l'absolu le cas échéant.
- `allow_negative_stock` est `false` par défaut (et `server_default=false`) :
  une sortie est refusée avec `InsufficientStockError` quand le niveau serait
  négatif. Le test de concurrence vérifie que N ventes parallèles de quantité
  totale > stock ne dépassent jamais le stock et se répartissent correctement
  (verrou `FOR UPDATE` + incrément atomique).

### Inventaires et transferts

- Un transfert passe par une machine à états `draft → shipped → received`
  (avec `cancel`) ; la réception partielle enregistre un **écart**
  (`quantity_shipped - quantity_received`) sans bloquer le mouvement.
- Un inventaire validé génère un mouvement `inventory` par ligne avec l'écart
  (compté − attendu), et met à jour le niveau. Il exige la permission
  `stock:validate`.

### Achats et fournisseurs

- **Bon de commande** à machine à états (`draft → ordered → sent → received →
  cancelled`) ; les colonnes de suivi sont distinctes (`sent_at`, `expected_at`,
  `cancelled_at`/`cancel_reason`) plutôt qu'un couple flou.
- **Réceptions partielles totalement cohérentes en une transaction** : lignes de
  réception, `quantity_received` cumulé sur les lignes du BC, totaux et mouvements
  de stock dans le même commit ; une réception ne peut pas passer la quantité
  commandée restante en négatif.
- **Factures fournisseur** liées à une réception (`purchase_receipt_id` nullable :
  facture sans réception possible), avec sous-total/taxes/total/reste à payer
  recalculés à partir des lignes.
- **Paiements** partiels et affectés à une ou plusieurs factures via
  `supplier_payment_allocations` ; un paiement ne peut pas excéder le reste dû
  réellement affecté. Le code de paiement (`code`) et le moyen de paiement
  (`payment_method_id` → `payment_methods`) remplacent les colonnes legacy
  (`payment_method_code`, `supplier_invoice_id` de la version initiale).
- **Retours fournisseur** = sortie de stock + avoir (`supplier_credit_notes`),
  rattachés au bon fournisseur et imputables sur une facture.
- **Balance âgée** en tranches nommées (`bucket_1_30` … `bucket_90_plus`) et
  relevé par fournisseur ; les totaux d'encours sont cohérents avec les factures
  moins les paiements affectés.
- Champs Sage `external_id` / `accounting_account` / `currency_code` / 
  `payment_terms_days` et `suppliers.credit_limit` / `outstanding_balance` ;
  la synchronisation Sage reste désactivée par défaut (`SAGE_SYNC_ENABLED=false`).
- **Permissions** : `suppliers:*` et `purchases:*` pour les achats/fournisseurs,
  `stock:*` pour le stock ; `allow_negative_stock` est lu côté société
  (`companies.allow_negative_stock`, faux par défaut).
- **Soft delete** partout : les unicités sont des index uniques *partiels*
  (`WHERE deleted_at IS NULL`), donc un enregistrement supprimé libère son code
  sans casser l'historique (d'où l'index unique partiel sur
  `supplier_credit_notes` / `supplier_payments` etc.).

### Schéma et migrations

- **Ordre obligatoire : le rôle `casse_app` existe avant les migrations.** La
  migration initiale (`0001_initial`) vérifie la présence du rôle et exécute les
  `GRANT` vers `casse_app` ; si le rôle manque, `alembic upgrade head` échoue
  avec un message explicite. Le rôle se crée **hors migration**, une seule fois
  par cluster, avec `scripts/create_app_role.sql` (ou `make app-role`). C'est
  pour cette raison que l'étape figure dans le README d'installation avant
  l'application des migrations.
- `scripts/check_migrations.py` rejoue la chaîne entière sur une base neuve et
  vérifie head + trigger d'immuabilité + 20 tables attendues.
- `scripts/schema_diff.py` compare le modèle SQLAlchemy à la base réelle et doit
  afficher « aucun écart » ; c'est le garde-fou qui a rattrapé le défaut de la
  migration phase 3 (tables/colonnes d'achats et `allow_negative_stock`
  absents de la chaîne, table `stocks` orpheline).
- La migration de réconciliation `9f4e8c1a7b2d` est **idempotente** (chaque
  opération est conditionnée à l'absence de l'objet) pour être rejouable sur une
  base déjà patchée manuellement lors d'un déploiement.

## 12. Module Clients : soldes, journal et rôles par défaut

### Cache payé/restant des factures

- Le journal des créances (`invoice_payments`, `customer_credit_notes`,
  `customer_deposits`) est **append-only** : un trigger refuse `UPDATE` et
  `DELETE`, et le rôle `casse_app` n'en a pas le droit. Toute correction est une
  **écriture inverse** (paiement négatif, avoir, remboursement).
- `invoices.paid_amount` et `invoices.remaining_amount` ne sont qu'un **cache**
  recalculé depuis le journal par `services.customers.invoice_journal_state()`.
  `record_payment()` verrouille la facture (`SELECT … FOR UPDATE`) puis relit le
  restant dû avant d'écrire, donc deux paiements concurrents sur la même facture
  ne peuvent pas dépasser le restant : le second attend le commit du premier.
- Toute écriture au journal hors `record_payment()` (avoir appliqué, écriture
  inverse insérée directement) doit appeler `recompute_invoice_cache()` pour
  réaligner le cache. Les tests vérifient l'égalité cache = journal après
  paiement, avoir et écriture inverse.

### Matrice des rôles par défaut pour `customers:*`

`*` signifie toutes les permissions `customers:*`, y compris
`customers:view_balances` (permission hors matrice standard, définie dans
`EXTRA_PERMISSIONS`).

| Rôle système | Permissions clients | Soldes visibles (`view_balances`) |
|---|---|---|
| `super_admin` | `*` (toutes) | Oui |
| `admin` | `*` (toutes) | Oui |
| `manager` (Gérant) | `customers:*` | Oui |
| `accountant` (Comptable) | `customers:view`, `customers:view_balances` | Oui |
| `cashier` (Caissier) | `customers:view`, `customers:create` | Non (masqué) |
| `storekeeper` (Magasinier) | Aucune | Non (aucun accès) |

- Sans `customers:view_balances` : `balance` est omis de la liste et de la fiche
  client ; relevé, balance âgée (par client et globale) et `credit-check`
  renvoient `403` ; l'export CSV ne contient aucune colonne de solde.
- Les réponses de paiement et de créance omettent aussi `balance` sans cette
  permission. Le Caissier peut donc encaisser et créer un client, mais ne voit
  jamais les soldes.
- Ces valeurs viennent de `app.core.permissions.DEFAULT_ROLES` ; elles sont
  recopiées en base par le seed. Modifier un rôle en base ne change pas ce
  fichier : la matrice documentée est celle livrée par défaut.

### Exécution locale sous Windows (SQLAlchemy en pur Python)

- Les extensions C de SQLAlchemy (8 fichiers `.pyd`) sont **désactivées** dans
  `Backend/.venv` : chaque fichier est renommé en `.pyd.disabled`. SQLAlchemy
  fonctionne alors en pur Python. C'est un réglage **local**, non versionné, qui
  ne change ni le code ni les dépendances.
- Raison : sous Windows, le chargement de ces DLL peut être bloqué ou ralenti par
  l'antivirus (fichiers verrouillés, faux positifs). Une **exclusion antivirus**
  du dossier du projet et de `Backend/.venv` est recommandée pour éviter les
  erreurs d'import et les ralentissements.
- **Aucun effet en Docker** : l'image installe ses propres paquets ; les `.pyd`
  y restent actifs et les tests/CI tournent avec les extensions.
- Pour réactiver les extensions en local, retirer le suffixe `.disabled` des
  fichiers concernés, puis relancer l'application.
