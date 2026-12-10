# ADR-008: Deployment Secrets per Environment

- Status: Proposed
- Date: 2026-12-06
- Builds on: ADR-006 (production deployment, whose decision 7 keeps production secrets in the VM's `.env`)
- Extended by: ADR-015 (one broker user per client, with passwords supplied per environment)

## Context

NFR-SEC-02 requires that secrets are never committed and are injected at deployment through a secret-management
mechanism. NFR-DEP-02 requires development and production to be isolated, including their credentials, and
NFR-DEP-05 requires configuration and secrets to be managed explicitly per environment.

The first real secret is the access-token key pair of ADR-005: core signs with `JWT_PRIVATE_KEY`, ticketing and
notification verify with `JWT_PUBLIC_KEY`. Until now the CI deploy job ran with the placeholders from
`.env.example`, which core could not use to issue tokens. Change `add-accounts-and-authentication` decides where
the key pair comes from in CI (TD-010 of that change).

The two deployment environments run in different places:

- **Development** is the throwaway stack that the `Container Build & Development Deployment` job starts on a
  GitHub-hosted runner for every pull request and tears down at the end.
- **Production** is the persistent Docker Compose stack on the university VM (Xen Orchestra, `dei-prod-vm`),
  deployed by the `deploy-production` job on the VM's self-hosted runner on every push to `main` (ADR-006). That
  job runs `docker compose --env-file .env up --build -d` in `/opt/metroisjustabus`, using a `.env` file kept on
  the VM. ADR-006 already decides that production credentials, the JWT key pair included, live only in that
  file.

What was still open is where the development deployment gets its secrets, and the rules that apply to both
environments. They cover every later secret as well as the key pair, so they are recorded here as a
project-wide decision.

## Decision

- **Development (CI): generated in each run.** The development stack lives only as long as its job, so its
  secrets can too. The deploy job's first step generates a fresh RSA 2048 key pair with `openssl` and exports it
  through `$GITHUB_ENV` without printing it. Docker compose gives shell variables priority over `--env-file`
  values, so the placeholders in `.env.example` are overridden without a second file. The key is gone when the
  runner is. A later secret that cannot be generated in the job, such as a third-party API key, needs a stored
  development value; a GitHub environment `development` is then the place for it.
- **Production (VM): the git-ignored `.env` on the VM, as ADR-006 decides.** Production secrets live only in
  `/opt/metroisjustabus/.env` on the production VM, readable only by the account that runs the self-hosted
  runner (mode `600`). The deploy job's `git reset --hard` leaves the file alone because `.env` is git-ignored;
  the job changes only its `GIT_COMMIT` line. The VM administrators write the secrets by hand on the VM. Secret
  values are never copied into the repository, GitHub or job logs.
  The file holds the database passwords, the access-token key pair, the broker administrator password
  `RABBITMQ_PASSWORD` and the broker client passwords `RABBITMQ_CORE_PASSWORD`,
  `RABBITMQ_TICKETING_PASSWORD`, `RABBITMQ_NOTIFICATION_PASSWORD` and `RABBITMQ_DLQ_REPLAY_PASSWORD`
  (ADR-015). The development job generates the same five broker passwords for each run, like the key pair.
- **Separate values per environment.** A key pair, password or other credential is never shared between
  development, production and local machines.
- **Local development** keeps using the git-ignored `.env` that `make dev-keys` writes. `.env.example` keeps
  placeholders only and lists every variable each environment must set.
- **Rotation of the access-token key pair.**
  - Development: every run uses a new pair, so there is nothing to rotate.
  - Production: run `python infra/dev_keys.py /opt/metroisjustabus/.env` on the VM, which replaces both values,
    and redeploy, which rerunning the `deploy-production` job or `docker compose --env-file .env up -d` does.
    Tokens signed with the old key stop verifying and users log in again.

## Consequences

- Secret values never reach git, and no secret is stored in GitHub: the development key exists only on the runner
  during its job, and production secrets are never sent to GitHub at all.
- Development needs no setup and works the same for pull requests from forks. Only the VM's `.env` is set up by
  hand, before the first production deployment that needs a new secret.
- A missing or invalid key makes the deployment fail. Core refuses to start and names the variable without
  printing its value. In development the job then fails. In production the probes of `deploy-production` fail
  and the job rolls back to the last healthy commit (ADR-006), while the new containers keep restarting under
  `restart: unless-stopped` until then.
- The CI run does not exercise how production receives its key. Production reads the VM's `.env`, which no CI
  mechanism could test from a GitHub-hosted runner either; `deploy-production`'s probes check it on every
  deployment.
- A new required secret must be added to the VM's `.env` before the change that needs it is merged to `main`,
  because that merge deploys immediately. The pull request that introduces the secret says so in its review notes.
- Anyone with shell access to the VM as the runner's account can read the production secrets. Access to the VM
  is limited to the team's administrators.
- Production secrets have no copy outside the VM. A rebuilt VM needs new values, and for the key pair that only
  means users log in again.

## Alternatives

- **GitHub environment secrets for production.** The `deploy-production` job would declare
  `environment: production` and write its secrets into the VM's `.env`, giving one mechanism and GitHub's
  required reviewers as a gate before production (NFR-CI-06). Rejected for now because the team chose the
  VM-local `.env` of ADR-006. It keeps production credentials off GitHub entirely and needs no change
  to that job. It can still be adopted later without changing any variable names.
- **GitHub environment secrets for development.** The deploy job would declare `environment: development` and
  map its secrets into `env`. This was the first version of this decision. Rejected: a repository admin would have
  to create and rotate the secrets, GitHub passes no secrets to pull requests from forks, and the stored key would
  protect nothing that outlives the job. It also tests no more of production's path than a generated key does.
- **Development key pair committed to the repository.** Rejected: violates NFR-SEC-02, and a committed key would
  also be trusted by anyone who reads the repository.
- **External secret manager (HashiCorp Vault, a cloud key vault).** Rejected for now: a new component to run and
  secure for a handful of secrets. It can be adopted later behind the same environment variables.
