# HealthIntel AI frontend

React + TypeScript + Vite dashboard for the local-first HealthIntel AI synthetic operations demo.

## Run locally

Requirements: Node.js 22+ and npm 10+.

```sh
npm install
npm run dev
```

The Vite dev server listens on port `8080` and proxies relative `/api` requests to the local FastAPI server on `127.0.0.1:8000`. Set `VITE_API_BASE_URL` only when the API is hosted on a different origin, for example:

```sh
VITE_API_BASE_URL=http://localhost:8000 npm run dev
```

If the API cannot be reached, the dashboard presents a clearly marked synthetic preview. Approval actions stay disabled in preview mode. No real patient data should be entered.

## Container

From the repository root, Docker Compose builds this directory and serves the frontend on port `8080`. Nginx serves the Vite build and proxies `/api/` requests to the Compose service named `api` on port `8000`.

## Build check

The production build is `npm ci && npm run build`. It was verified successfully with Vite 6.4.1; Vite transformed 1,579 modules and produced the production bundle in `dist/`.
