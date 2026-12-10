# ADR-006: Production Deployment to a VM with a Self-Hosted Runner

- Status: Proposed
- Date: 2026-12-06
- Extends: ADR-002 (which covers only the development deployment on pull requests)
- Extended by: ADR-008 (where the development deployment gets its secrets, and rules for both environments)

## Context

The final delivery (2026-12-11) needs the system running in production (NFR-DEP-09), with a deployment strategy
that is selected, implemented and justified (NFR-DEP-04), validated automatically with a way to recover from a
failed deployment (NFR-DEP-06), and production kept apart from development in hosts, data and credentials
(NFR-DEP-02, NFR-DEP-05). "Production infrastructure tooling" is an open decision in `openspec/config.yaml`.

ADR-002 deploys every pull request to a throwaway GitHub-hosted runner and tears it down. Nothing keeps running
after the job, so it cannot serve as production. The team has one persistent VM (`dei-prod-vm`) on the
university's Xen Orchestra platform. It sits behind the university network, so GitHub cannot open connections
to it.

## Decision

1. **Host:** the whole Docker Compose stack runs on the VM, from a git checkout in `/opt/metroisjustabus`. All
   services use `restart: unless-stopped`, so the stack comes back after a crash or a VM reboot.
2. **Runner and trigger:** a GitHub Actions self-hosted runner on the VM runs the `deploy-production` job in
   `.github/workflows/ci-cd.yml`, only for a push to `main`. The runner connects out to GitHub, so the VM needs
   no inbound access. Pull-request code never runs on it.
3. **Gate:** `deploy-production` needs `container-build-and-deploy-check`, which itself needs the test, lint,
   frontend and OpenSpec jobs. Only a commit whose stack already started and passed the probes on a clean runner
   reaches production. Deploys never overlap (concurrency group `production-deploy`, no cancellation).
4. **Release:** the job checks out exactly the pushed commit (`$GITHUB_SHA`), writes its short SHA to
   `GIT_COMMIT` in the VM's `.env` and runs `docker compose up --build -d`. Application images are tagged
   `metroisjustabus/<component>:<short SHA>` (naming rule in `openspec/config.yaml`), so every release keeps
   its own images.
5. **Validation:** the job waits up to about 60 s for web's `/health`, and for every backend's `/health` to be
   `ready` and its `/version` to report the deployed commit (NFR-OBS-04, NFR-OBS-06). Since
   `add-broker-observability`, it also waits for `rabbitmq`, `core-worker` and `notification-worker` to be
   healthy and for `rabbitmq-definitions` to have exited 0 (`infra/deploy/check-containers.sh`), because the APIs
   do not depend on the broker and would pass with a dead one. The observability services (ADR-014) are only
   reported after a healthy deploy and never fail it.
6. **Recovery:** after a healthy deploy, the job writes the full SHA to `/opt/metroisjustabus/.last-healthy-commit`.
   If the probes fail, it checks out that commit, points `GIT_COMMIT` back at it and restarts the stack from
   that commit's images (rebuilding only if they were removed), probes again and fails the run either way, so
   the team sees that the pushed commit is not live.
7. **Secrets:** production credentials live only in `/opt/metroisjustabus/.env` on the VM (database owner and
   application passwords, the broker administrator password and one password per broker client (ADR-016),
   JWT key pair). `docker-compose.yml` reads every password from the environment and refuses to start without
   the database and broker passwords. `.env.example` keeps dummy
   development values for CI.

## Manual recovery

Use this when there is no recorded healthy commit (first deploy) or the automatic rollback also fails. On the VM:

```bash
cd /opt/metroisjustabus
git log --oneline -10                     # pick the commit to return to
git reset --hard <sha>
sed -i "s/^GIT_COMMIT=.*/GIT_COMMIT=$(git rev-parse --short HEAD)/" .env
docker compose --env-file .env up -d --build
git rev-parse HEAD > .last-healthy-commit # once the probes pass again
```

Data is not rolled back: volumes stay as they are. Migrations must stay compatible with the previous release
(add first, remove in a later release; `openspec/config.yaml` and ADR-004), so the older code still runs on the
newer schema.

## Consequences

- Every merge to `main` reaches production in minutes, with the commit visible in `GET /version`.
- A failed release returns to the previous one without anyone logging in to the VM, except on the first deploy.
- `docker compose up` recreates changed containers, so passengers see a short outage during each deploy.
  NFR-DEP-07 (Should) is only partly met. Zero-downtime deploys would need a second instance and a proxy switch,
  which is not planned for this delivery.
- Old images build up on the VM. Remove unused ones from time to time with `docker image prune`, keeping the
  current and last healthy tags.
- The VM's `.env` is not in git. Whoever changes a production secret also updates that file. Postgres sets a
  database owner's password only when its volume is first created; changing it later needs `ALTER ROLE`.
- The runner is a machine the team maintains: it must stay registered and online, or deploys queue.

## Alternatives

- **GitHub-hosted runner deploying over SSH:** rejected. The VM accepts no inbound connections from GitHub, and
  it would put an SSH key for production into repository secrets.
- **Build on CI, push to a registry (GHCR), pull on the VM:** the clean way to get versioned artifacts, but it adds
  a registry, credentials and a second pipeline stage. Local SHA-tagged images give the same rollback for one
  VM. Revisit if there is ever more than one production host.
- **Kubernetes or a blue-green setup:** would give zero downtime but needs more hosts and tooling than one VM
  and five students can run before the final delivery.
- **Manual deployment:** rejected. NFR-DEP-06 asks for automatic validation, and manual steps are not
  reproducible (NFR-DEP-03).
