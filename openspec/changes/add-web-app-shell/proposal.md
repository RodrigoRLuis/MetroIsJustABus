# Proposal

## Why

The passenger web application (`web`) currently consists only of a single-file placeholder (`web/src/main.tsx`) with no routing, mobile-first layout, translation files, typed backend clients, or graceful degradation when a backend service is unavailable. Implementing the application shell and API integration foundation unblocks all passenger and staff feature screens (Issues #57–#62).

Requirements: NFR-USA-01 (Must), NFR-USA-04 (Could), NFR-AVL-03 (Should)

## What Changes

- Add responsive mobile-first application shell with navigation and routing separating passenger and staff areas.
- Add typed HTTP API clients for `core`, `ticketing`, and `notification` based on `contracts/openapi/`, propagating `X-Correlation-Id`, parsing standard `{"error": {"code", "message", "correlation_id"}}` envelopes, and enforcing per-request timeouts.
- Add per-backend health status and graceful degradation UI so a failure in one backend only degrades the dependent section without breaking the rest of the app.
- Add translation files (English default, Portuguese optional) and an i18n helper so no user-facing text is hard-coded.
- Add nginx SPA fallback configuration (`try_files`) in `web/` so client-side routes work inside the container, and add frontend unit/component tests.

## Capabilities

### New Capabilities

- `web-app-shell`: Responsive passenger and staff web application shell, routing, translation support, typed backend API client boundary, and graceful degradation behavior.

### Modified Capabilities

*(none)*

## Impact

- **Owning component**: `web` (`web/src/`, `web/package.json`, `web/Dockerfile`, `web/nginx.conf`).
- **Contracts**: Consumes existing `contracts/openapi/core-v1.yaml`, `contracts/openapi/ticketing-v1.yaml`, and `contracts/openapi/notification-v1.yaml` (`/health`, `/version`, and standard error envelope).
- **Tests**: Frontend unit/component tests in `web/src/` (`vitest` / `@testing-library/react`), plus CI verification via `npm run build` and `npm test`.
- **Deployment / Config**: `web/Dockerfile` (copy `nginx.conf` for SPA routing and proxy/CORS-safe runtime config) and `.env.example` / `docker-compose.yml` if backend base URLs are configured for `web`.
