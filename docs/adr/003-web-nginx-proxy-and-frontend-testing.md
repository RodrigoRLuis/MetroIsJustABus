# ADR-003: Web Nginx Reverse Proxy and Frontend Test Tooling

- Status: Accepted
- Date: 2026-12-04

## Context

The React/TypeScript `web` application communicates with three independent backend services (`core`, `ticketing`, `notification`) over HTTP/REST (`NFR-ARC-02`, `NFR-COM-04`). In containerized deployments, calling backend ports directly from the browser introduces cross-origin (CORS) issues and couples frontend builds to host-specific port mappings. Additionally, the `web` component needs an automated unit and component test runner (`NFR-TST-01`) integrated into CI (`ADR-002`).

## Decision

1. **Nginx Same-Origin Reverse Proxy (`web/nginx.conf`)**:
   - Serve the SPA from `/` with `try_files $uri $uri/ /index.html` and expose `GET /health` directly from nginx.
   - Proxy `/api/core/`, `/api/ticketing/`, and `/api/notification/` to `core:8000`, `ticketing:8001`, and `notification:8002` respectively, forwarding `X-Correlation-Id`.
   - Use Docker's embedded DNS resolver (`resolver 127.0.0.11 valid=10s;`) with variable-based `proxy_pass` and `rewrite` so nginx resolves upstreams per request rather than at startup, ensuring a missing backend yields HTTP 502 only on its own prefix without crashing `web` (`NFR-AVL-03`).
2. **Frontend Test Stack (`web/package.json`, `web/vite.config.ts`)**:
   - Adopt `vitest`, `jsdom`, `@testing-library/react`, and `@testing-library/jest-dom` for frontend unit and component tests, executed in CI (`npm test`).

## Consequences

- Browser requests stay same-origin in Docker Compose and production nginx deployments.
- `web` starts and serves `/` even when one or more backend containers are stopped or unhealthy.
- Frontend regressions are caught automatically by `npm test` in CI before merge.
