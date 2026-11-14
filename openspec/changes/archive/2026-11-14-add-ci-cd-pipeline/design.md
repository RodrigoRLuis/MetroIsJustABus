# Design

## Context

The repository has container manifests, backend/frontend source skeletons, and local test runners, but no continuous integration or automated deployment pipeline. Course Milestone 2 requires an automated build, automated tests, code quality checks, containerization, and automated deployment to a development environment by November 17, 2026. See proposal.md for motivation.

## Goals / Non-Goals

**Goals:**
- Provide a GitHub Actions pipeline triggered on Pull Requests and PR updates.
- Run Python linting (`ruff`), Python test suite (`pytest`), frontend build (`npm run build`), and OpenSpec strict validation.
- Build reproducible Docker images for all application containers (`core`, `ticketing`, `notification`, `web`).
- Deploy the compose topology in an isolated GitHub Actions development runner environment and execute automated health probe verifications against `/health` and `/version`.
- Document decisions in an Architecture Decision Record (`docs/adr/002-ci-cd-pipeline-and-deployment-strategy.md`).

**Non-Goals:**
- Production cloud infrastructure provisioning (Kubernetes, AWS, Azure, GCP clusters).
- Deployment to live public domains or passenger mobile apps.
- Production zero-downtime blue-green or canary routing (deferred to final delivery / production milestones).

## Decisions

### TD-001 — GitHub Actions as CI/CD Platform
Serves: NFR-DEP-04, NFR-DEP-06

GitHub Actions is chosen because the code repository, issues, and pull requests are hosted on GitHub. It eliminates the operational overhead of managing external CI servers (e.g. Jenkins), supports native Docker and Docker Compose workflows, provides clear matrix logs, and natively gates PR merging with status checks.

Alternatives considered:
- **GitLab CI / Bitbucket Pipelines**: Rejected as the project is already hosted on GitHub and migrating hosts is unnecessary overhead.
- **Jenkins / TeamCity**: Rejected due to self-hosting maintenance and runner resource costs.

### TD-002 — Isolated GitHub Actions Runner as Development Deployment Environment
Serves: NFR-DEP-02, NFR-DEP-04, NFR-DEP-06

For Milestone 2, the development deployment environment runs within an isolated GitHub Actions job executing `docker compose up -d` using development environment parameters (`.env.example`). Automated curl/REST probes poll `/health` and `/version` for each deployed backend and verify HTTP 200 responses.

Alternatives considered:
- **Dedicated External VM via SSH**: Adds credentials management, server maintenance, and firewall/network configuration risks prior to final infrastructure selection.
- **PaaS (Render / Railway / Fly.io)**: Deferring cloud hosting provider selection keeps Milestone 2 decoupled from external billing and DNS setup until the team ADR on production infrastructure.

### TD-003 — Triggering on Pull Requests and PR Updates
Serves: NFR-TST-05, NFR-DEP-06

The workflow triggers on `pull_request: [opened, synchronize, reopened]` targeting `main`. This guarantees that every change is validated before merging, preventing broken builds or failing tests from entering the `main` branch.

Alternatives considered:
- **Nightly scheduled builds**: Insufficient for continuous integration; feedback is too slow.
- **Push directly to feature branches**: PR-targeted triggers prevent redundant runs on WIP local commits while catching issues on all PR updates.

## Risks / Trade-offs

- [Risk: Slow frontend/backend dependency downloads on CI runners] → Mitigation: Leverage GitHub Actions cache (`actions/setup-python` and `actions/setup-node` caching).
- [Risk: Container startup race conditions during deployment health checks] → Mitigation: Use bounded polling loops with timeouts checking `/health` until services are ready rather than fixed sleep delays.

## Migration Plan

All configuration is additive:
- New workflow file `.github/workflows/ci-cd.yml`
- New ADR `docs/adr/002-ci-cd-pipeline-and-deployment-strategy.md`
Rollback is deleting or disabling the workflow file.
