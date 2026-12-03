# Hosting options

## GitHub Pages: read-only demo

GitHub Pages serves static files. Jobbr's real work (database, browser agent, models) needs a server, so what Pages can
host is the **interface with captured sample data**: every page renders, nothing can be changed.

- Build: `make demo` (`JOBBR_STATIC=1 NEXT_PUBLIC_DEMO=1 npm run build`) writes `frontend/out/`.
- Deploy: `.github/workflows/pages.yml` builds and publishes on every push that touches `frontend/`.
- One-time repository setting: **Settings → Pages → Source: GitHub Actions**. Pages on a private repository needs a
  paid GitHub plan; on a public repository it is free.
- The sample data in `frontend/public/demo/` belongs to a fictional candidate. Regenerate it from a real local run with
  `node frontend/scripts/capture-demo.mjs` (start the API with an empty data directory and the web app first).

## Running the real app for yourself

Your own computer or any small Linux server with Docker: see [installation.md](installation.md).

## Optional: Supabase and Cloudflare

Neither is required and neither is used by default.

- **Supabase as the database.** Set `JOBBR_DATABASE_URL` to the project's Postgres connection string and enable the
  `vector` extension. The API, worker and browser still run on your machine or server.
- **Cloudflare Tunnel** to reach a home-hosted Jobbr from elsewhere over HTTPS without opening ports. Set
  `JOBBR_PUBLIC_URL` to the tunnel hostname and `JOBBR_COOKIE_SECURE=true`. Put Cloudflare Access in front of it:
  Jobbr holds your personal documents.
- **Cloudflare Pages** can host the same static demo as GitHub Pages (`frontend/out`).

Free tiers of hosted services have their own limits and terms; Jobbr itself adds none.
