# ADR-003: JWT Verification with HS256 and a Shared Secret

- Status: Proposed (decided for `add-notification-service` on 2026-11-15; awaiting confirmation by
  the core owner, who will issue the tokens)
- Date: 2026-11-15

## Context

Every service must verify the JWT and the role itself before business logic (NFR-SEC-01,
invariant 2). The repository has no JWT code yet and core does not issue tokens. Notification is
the first service with passenger endpoints, so it needs a verification scheme now, and the scheme
is project-wide because core, ticketing and notification must all accept the same token.

## Decision

- Tokens are signed with `HS256`. Each backend receives the same secret in `JWT_SECRET`, injected
  at deployment and never committed (NFR-SEC-02). `.env.example` holds a development-only value.
- Verifiers accept only `HS256` and require these claims:
  - `sub`: the account id, a UUID.
  - `role`: `passenger` or `staff`.
  - `exp`: expiry, as a UTC timestamp.
- The account a request acts on is always `sub`. Identifiers in the path or body never select an
  account.
- A missing, malformed, expired or wrongly signed token is 401 `UNAUTHENTICATED`. A valid token
  with a role the endpoint does not allow is 403 `FORBIDDEN`.
- Python services verify with PyJWT.

## Alternatives considered

- **RS256, core signs with a private key and other services hold the public key.** A verifier
  could then not forge tokens. Rejected for now: it needs key generation, distribution and
  rotation in core before any service can be tested, and there is no accounts code yet.
- **Opaque tokens checked by calling core.** Rejected: notification is not allowed to call core
  (ADR-001), and every request would depend on core being up (NFR-AVL-02).
- **Hand-written HMAC verification.** Rejected: security-sensitive code the team would have to
  maintain and defend, where a maintained library exists.

## Consequences

- Any service that holds the secret can also mint tokens. This is accepted while all services are
  ours and run on an internal network (NFR-SEC-05).
- Moving to RS256 later changes one verification function per service and the secret's name; the
  claims stay the same.
- Core must issue tokens with exactly these claims. Until it does, tests and local smoke checks
  mint their own tokens with the development secret.
