# ADR-004: Access Tokens Signed with an RS256 Key Pair

- Status: Proposed
- Date: 2026-11-28

## Context

Core owns accounts and issues the JWT access tokens that passengers and staff use (FR-ACC-02, NFR-SEC-01).
Every backend must verify the token and role itself, before any business logic (project invariant 2).
Notification must never call core (ADR-001), so a backend cannot ask core whether a token is valid or fetch
the verification key from core at runtime.

## Decision

- Core signs access tokens with RS256. The private key (`JWT_PRIVATE_KEY`) is configured for core only.
- Ticketing and notification verify tokens locally with the public key (`JWT_PUBLIC_KEY`), supplied through
  environment configuration. No backend fetches a key from core.
- The claims are `sub` (account UUID), `role` (`passenger` or `staff`), `iss` (`core`), `aud`
  (`metroisjustabus`), `iat` and `exp`. A token lives 30 minutes and carries no email, name or other personal
  data. There are no refresh tokens.
- The claims contract is the JSON Schema `contracts/tokens/access-token-v1.schema.json`; the login endpoint
  `POST /api/v1/sessions` is specified in `contracts/openapi/core-v1.yaml`.

## Consequences

- A key pair must be generated and injected per environment; `.env.example` holds placeholders only, and
  `make dev-keys` writes a local development key pair into the git-ignored `.env`.
- A token cannot be revoked before it expires. The 30-minute lifetime bounds the exposure, and the passenger
  logs in again after expiry.
- Rotating the key needs a coordinated configuration change of all backends.

## Alternatives

- **HS256 shared secret.** Rejected: every service holding it could forge staff tokens.
- **JWKS endpoint on core.** Rejected: it would need a notification-to-core call, which the architecture
  forbids.
