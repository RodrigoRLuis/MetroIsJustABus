# ADR-002: CI/CD Pipeline and Development Deployment Strategy

- Status: Accepted
- Date: 2026-11-14

## Context

Milestone 2 (due 2026-11-17) requires:
1. Automated build from the repository.
2. Automated test suite execution.
3. Code-quality checks (linting/static analysis).
4. Containerized application with reproducible Docker builds.
5. Deployable version produced.
6. Automated deployment to a development environment with automated validation.

The project is hosted on GitHub with pull requests used for change review.

## Decision

1. **Platform**: Use GitHub Actions (`.github/workflows/ci-cd.yml`).
2. **Trigger Policy**: Trigger on `pull_request` (opened, synchronize, reopened) targeting `main`. Every proposed change is validated before merging.
3. **Workflow Security**:
   - Grant CI jobs only `contents: read` access.
   - Do not use `pull_request_target` or expose repository secrets to pull-request jobs.
4. **Quality & Validation Steps**:
   - Python code quality with `ruff check`.
   - Automated backend unit and contract tests with `pytest`.
   - Web frontend build and type checks with `npm run build`.
   - OpenSpec process governance check with `openspec validate --all --strict`.
5. **Containerization**:
   - Build multi-container topology (`core`, `ticketing`, `notification`, `web`) using `docker compose build`.
6. **Development Environment & Deployment Strategy**:
   - For development deployment validation, run the multi-container stack in an isolated GitHub Actions runner environment using `docker compose up -d` with `.env.example`.
   - Validate deployment health automatically by polling `/health` and `/version` endpoints across all backend services until ready (or timeout after 60 seconds).
   - Any health probe failure fails the pipeline and prevents PR merge.
7. **Code Ownership and Review**:
   - Ownership follows the assigned component issues: Web App (#20) is owned by
     `@RodrigoRLuis`, Core Backend (#21) by `@dragondann`, Notification Service
     (#22) by `@JSimoes04`, Ticketing Service (#24) by `@simaocampanudo`, and
     Message Broker (#25) by `@amilcarcmiranda`.
   - Core Backend changes are assigned to `@dragondann` now that issue #21 has
     been claimed.
   - `.github/CODEOWNERS` assigns the CI/CD workflow paths to `@RodrigoRLuis`
     and maps application and event-transport paths to their explicitly assigned
     component owners. Other cross-component repository paths remain unassigned
     until a corresponding ownership issue exists.
   - Branch protection must require at least one CODEOWNER approval before merge.
   - The `main` branch requires the CI status checks and dismisses stale approvals
     after new commits.

## Consequences

- Automated quality gates and deployment smoke tests run on every pull request commit.
- Broken builds, lint errors, failing tests, or unstartable containers block merging to `main`.
- Development deployment is validated reproducibly on clean ephemeral runners without needing external VM maintenance or credentials during early development.
- Component ownership and review responsibility are traceable to the repository's
  ownership issues instead of being inferred from contributor identities.
