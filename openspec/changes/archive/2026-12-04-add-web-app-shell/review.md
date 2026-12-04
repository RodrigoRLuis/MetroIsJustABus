# Implementation Review

| Claim | Command | Exit code | Verdict |
|---|---|---:|---|
| NFR-USA-01: Passenger & staff area routing works (`test_nfr_usa_01_responsive_shell_and_area_routing`) | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm test"` | 0 | PASS |
| NFR-USA-01: Responsive layout without horizontal overflow at 360 px / 1280 px | Headless browser / Playwright layout check deferred to Issue #62 (E2E & accessibility tests); jsdom cannot verify CSS overflow | N/A | DEFERRED |
| NFR-USA-04: `en`/`pt` translation switching updates nav, headings, status, and `<html lang>` (`test_nfr_usa_04_language_switching`) | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm test"` | 0 | PASS |
| NFR-AVL-03, NFR-COM-05: Typed client sends `X-Correlation-Id`, parses `error.code`, retries `GET` once, never retries `POST` (`test_nfr_avl_03_api_client_correlation_and_error_envelope`, `test_nfr_avl_03_api_client_timeout_and_retry`) | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm test"` | 0 | PASS |
| NFR-AVL-03: Partial backend outage isolates failure to degraded service and renders banner with `correlation_id` (`test_nfr_avl_03_partial_backend_outage_isolates_failure`, `test_nfr_avl_03_degraded_banner_renders_with_correlation_id`) | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm test"` | 0 | PASS |
| NFR-AVL-03, NFR-DEP-01: Web container serves `:8080/`, `:8080/health`, and `:8080/api/core/health` (200) while `notification` is stopped (`:8080/api/notification/health` returns 502) | `docker compose --env-file .env.example up --build -d`, `stop notification`, `Invoke-WebRequest http://localhost:8080/`, `/health`, `/api/core/health`, `/api/notification/health` | 0 | PASS |
| NFR-TST-05: TypeScript typecheck and production bundle build pass | `docker run --rm -v "${PWD}/web:/app" -w /app node:22-alpine sh -c "npm ci && npm run lint && npm run build"` | 0 | PASS |
| NFR-TST-09: OpenSpec strict validation passes | `openspec validate add-web-app-shell --strict` | 0 | PASS |

## Review iterations and rework

- **PR #70 review (2026-11-26):**
  - Updated `web/nginx.conf` to use `resolver 127.0.0.11 valid=10s` with variable-based `proxy_pass` and added `location = /health`, and removed `depends_on` from `web` in `docker-compose.yml` so `web` starts and serves `/` even when a backend is down.
  - Updated `.github/workflows/ci-cd.yml` to run `npm ci` + `npm test` in `frontend-build` and probe `web` degradation when `notification` is stopped; updated `web/Dockerfile` to use `npm ci` with `web/package-lock.json`.
  - Updated `BackendClient` defaults to the consultation profile (`200 ms` timeout, `1` retry after `50 ms`), added per-call `timeoutMs`, and updated `generateCorrelationId()` fallback to generate a UUID v4 via `crypto.getRandomValues`.
  - Added `VITE_*_API_URL` build-time defaults to `.env.example`, set `document.documentElement.lang` in `I18nProvider`, upgraded `test_nfr_usa_04_language_switching` to test `App`, and added `docs/adr/003-web-nginx-proxy-and-frontend-testing.md`.
  - Aligned requirement IDs across `proposal.md`, `spec.md` (`NFR-COM-05` + timeout/retry scenario), `design.md`, and `review.md`, and unstaged/removed the unrelated `v1.1` PDF from the PR.
