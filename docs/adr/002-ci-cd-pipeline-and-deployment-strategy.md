# ADR-002: CI/CD Pipeline and Development Deployment Strategy

- Status: Accepted
- Date: 2026-11-14
- Extended by: ADR-006 (production deployment to the VM on pushes to `main`)
- Deviation recorded in: ADR-018 (the development environment runs on GitHub-hosted runners, not the self-hosted
  runner NFR-CI-08 asks for)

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
3. **Quality & Validation Steps**:
   - Python code quality with `ruff check`.
   - Automated backend unit and contract tests with `pytest`.
   - Web frontend build and type checks with `npm run build`.
   - OpenSpec process governance check with `openspec validate --all --strict`.
4. **Containerization**:
   - Build multi-container topology (`core`, `ticketing`, `notification`, `web`) using `docker compose build`.
5. **Development Environment & Deployment Strategy**:
   - For development deployment validation, run the multi-container stack in an isolated GitHub Actions runner environment using `docker compose up -d` with `.env.example`.
   - Validate deployment health automatically by polling `/health` and `/version` endpoints across all backend services until ready (or timeout after 60 seconds).
   - Any health probe failure fails the pipeline and prevents PR merge.

## Consequences

- Automated quality gates and deployment smoke tests run on every pull request commit.
  - Amendment (2026-12-09): a pull request that changes only `web/`, `openspec/`, the top-level Markdown files or the AI-review files skips the backend lint and test job. No backend test reads those paths. A `changes` job decides this from the merge commit's diff.
  - A skipped job counts as passing for the required check. The frontend, OpenSpec and container jobs still run.
  - Pushes to `main` always run the full pipeline before the production deploy.
- Broken builds, lint errors, failing tests, or unstartable containers block merging to `main`.
- Development deployment is validated reproducibly on clean ephemeral runners without needing external VM maintenance or credentials during early development.
