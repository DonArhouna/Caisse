# Frontend — Guide rapide

## Prérequis

- Node.js >= 18 (20 recommandé)
- npm (ou le gestionnaire choisi)

## Install

```bash
cd frontend
npm install
```

## Développement

```bash
npm run dev
```

L'application tourne sur `http://localhost:5173`. Elle pointe vers l'API par défaut sur `http://localhost:8000/api/v1` (configurable via `VITE_API_URL`).

## Build

```bash
npm run build
npm run preview
```

## Lint / typecheck

```bash
npm run lint
npm run typecheck
```

## Variables d'environnement

Copiez `.env.example` en `.env` et adaptez `VITE_API_URL` si nécessaire.

## Architecture (prévue)

- `src/App.tsx` : routeur (React Router) + thème.
- `src/theme.tsx` : thème clair/sombre (Zustand non encore utilisé pour le thème ; à finaliser).
- `src/api/client.ts` : client fetch basique (à enrichir avec TanStack Query, headers JWT, refresh).
- Composants shadcn/ui à installer via `npx shadcn-ui init` (non encore initialisé dans la phase 0).
- Layouts : sidebar + navbar indépendantes (scroll séparé), sidebar rétractable (mode icônes), menu filtré par permissions.
- Écran POS dédié (à créer en phase 6/7) : grille articles + image, recherche, scan, panier à droite, boutons paiement larges.

## Stack UI

- Tailwind CSS (configuration dans `tailwind.config.js`).
- shadcn/ui (à initialiser).
- lucide-react (icônes).
- TanStack Query (données serveur).
- React Hook Form + Zod (formulaires).
- TanStack Table (tableaux).
- Zustand (state global léger).
