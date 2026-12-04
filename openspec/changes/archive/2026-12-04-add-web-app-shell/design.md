# Design

## Context

`web/` currently has only `web/src/main.tsx` with a static placeholder and a minimal `getHealth` function, served in production via `nginx:1.27-alpine`. Every upcoming frontend issue (#57–#62) requires routing, a responsive mobile-first shell, externalized translations, and resilient typed clients for `core`, `ticketing`, and `notification`. See `proposal.md` for motivation.

## Goals / Non-Goals

**Goals:**
- Provide a clean, zero-bloat React + TypeScript application shell with mobile-first CSS and keyboard-accessible navigation landmarks.
- Provide a lightweight client-side router supporting passenger routes (`/`, `/lines`, `/tickets`, `/subscriptions`, `/account`) and staff routes (`/staff`) with nginx SPA fallback.
- Provide typed API clients for `core`, `ticketing`, and `notification` with `AbortController` timeouts, `X-Correlation-Id` generation/propagation, and structured `ApiError` parsing (`code`, `message`, `correlation_id`).
- Provide a React Context-based i18n provider with `en` (default) and `pt` translation dictionaries.
- Set up `vitest` + `@testing-library/react` in `web/` for automated component and API client unit tests.

**Non-Goals:**
- Implementing domain screens (schedules, ticket purchase, subscriptions, login forms, staff CRUD) — those belong to Issues #57–#61.
- Adding a heavy UI component library or external router dependency if lightweight state/History API routing or `react-router-dom` suffices (see TD-001).
- Modifying any backend service code or backend OpenAPI contracts.

## Decisions

### TD-001 — Lightweight History-API Router vs. External Routing Library
Serves: NFR-USA-01, KISS principle

Use a small typed History API router (`window.location.pathname` + `popstate` + `<Link>` helper) in `web/src/router.tsx` instead of adding `react-router-dom`. The app has a small, fixed set of top-level passenger/staff routes; a ~50-line typed router avoids external dependency churn and version mismatches with React 19 while supporting browser back/forward and deep links.

Alternatives considered:
- **`react-router-dom` v7**: Feature-rich, but adds external dependency weight and breaking-change surface for a handful of routes. Easy to swap in later behind our `<Link>` and route config if nested route loaders become necessary.

### TD-002 — Custom Lightweight i18n Dictionary Context vs. `i18next`
Serves: NFR-USA-04, KISS principle

Store translations in typed TypeScript/JSON dictionaries (`web/src/i18n/en.ts`, `web/src/i18n/pt.ts`) keyed by a shared `TranslationKey` type, exposed via a `useI18n()` React hook. TypeScript checks at compile time (`tsc --noEmit`) that every key exists in both `en` and `pt` and that no component passes an invalid key.

Alternatives considered:
- **`react-i18next`**: Powerful for pluralization/ICU, but overkill for this stage and lacks compile-time missing-key checks without extra plugins.

### TD-003 — Shared Typed `BackendClient` Base with Per-Service Clients and Nginx `/api/*` Reverse Proxy
Serves: NFR-AVL-03, NFR-COM-04, NFR-COM-05, Invariant 11

- **Communication**: Synchronous HTTP/REST over `fetch` (immediate UI response needed, NFR-COM-04), targeting `contracts/openapi/core-v1.yaml`, `ticketing-v1.yaml`, and `notification-v1.yaml` (`/health`, `/version`, and future `/api/v1/*` paths).
- **Timeout & Retries**: Follows the `openspec/config.yaml` consultation profile (`NFR-PRF-01` 500 ms target, Invariant 11): each request uses `AbortController` with a default 200 ms timeout (overridable per client or per call via `RequestOptions.timeoutMs`). Only idempotent `GET` requests are retried once after a 50 ms delay on network/timeout/503 errors (450 ms worst case); non-idempotent `POST` requests are never auto-retried (`NFR-COM-05`, `NFR-COM-06`).
- **Error & Degradation**: Non-2xx responses parse `{"error": {"code", "message", "correlation_id"}}` into a typed `ApiError`. Each service (`core`, `ticketing`, `notification`) has its own independent client instance and health state in the shell, so one unreachable backend marks only its own status/section as degraded (`NFR-AVL-03`).
- **Base URLs & Dynamic Nginx Resolution**: Configurable at build time via Vite env vars (`VITE_CORE_API_URL`, `VITE_TICKETING_API_URL`, `VITE_NOTIFICATION_API_URL`, documented in `.env.example`), defaulting to `/api/core`, `/api/ticketing`, `/api/notification`. `web/nginx.conf` uses `resolver 127.0.0.11 valid=10s` with variable-based `proxy_pass` and `rewrite` so missing backends return 502 on their own prefix instead of crashing nginx at startup (documented in `docs/adr/003-web-nginx-proxy-and-frontend-testing.md`).

Alternatives considered:
- **Single monolithic API client**: Rejected because it couples error states across backends and violates per-service graceful degradation (`NFR-AVL-03`).

### TD-004 — Vitest + Testing Library for Frontend Automated Tests
Serves: NFR-TST-01, NFR-TST-05, NFR-TST-09

Add `vitest`, `jsdom`, `@testing-library/react`, and `@testing-library/jest-dom` as `devDependencies` in `web/package.json` with a `"test": "vitest run"` script, executed in `.github/workflows/ci-cd.yml` (`frontend-build` job) using `npm ci` against the committed `web/package-lock.json` (documented in `docs/adr/003-web-nginx-proxy-and-frontend-testing.md`). Vitest integrates natively with `web/vite.config.ts` and TypeScript without separate Babel/Jest config.

## Risks / Trade-offs

- [Risk: CORS issues when `web` on `:8080` calls `core` on `:8000` directly from browser] → Mitigation: `web/nginx.conf` proxies `/api/core/`, `/api/ticketing/`, `/api/notification/` to the internal compose service names (`core:8000`, `ticketing:8001`, `notification:8002`) when running in Docker, while Vite dev server or `VITE_*_API_URL` overrides work for local dev.
- [Risk: CI `container-build-and-deploy-check` probes `http://localhost:8080/`] → Mitigation: `nginx.conf` continues to serve `/index.html` with HTTP 200 on `/`, preserving full compatibility with `.github/workflows/ci-cd.yml`.

## Migration / Rollback Plan

All changes are confined to `web/` (`web/src/`, `web/package.json`, `web/nginx.conf`, `web/Dockerfile`). No database migrations or backend changes are involved. Rollback is reverting the PR commit.
