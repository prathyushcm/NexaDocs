# NexaDocs Web (`web/`)

Next.js (App Router) + React + TypeScript + Tailwind CSS foundation for the NexaDocs migration to Vercel (Phase 2).

See the repository root [`README.md`](../README.md) for the full architecture overview, environment variable names, security guidelines, and migration status.

## Local Setup

```powershell
npm install
Copy-Item .env.example .env.local
# Fill in your values inside .env.local (never commit it)
npm run dev
```

## Scripts

- `npm run dev` — Start local development server (`http://localhost:3000`)
- `npm run lint` — Run ESLint
- `npm run build` — Build production bundle
- `npx tsc --noEmit` — Type-check TypeScript
