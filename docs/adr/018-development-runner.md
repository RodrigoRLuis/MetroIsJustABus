# ADR-018: Development Environment on GitHub-Hosted Runners

- Status: Proposed
- Date: 2026-12-11
- Requirements: NFR-CI-08 (deviation), NFR-CI-04, NFR-CI-05
- Builds on: [ADR-002](002-ci-cd-pipeline-and-deployment-strategy.md) (development deployment on a throwaway
  runner), [ADR-006](006-production-deployment.md) (the self-hosted runner on the production VM)

## Context

NFR-CI-08 (Must) says the pipeline shall run on a self-hosted CI/CD runner in the development environment, and the
brief asks for that environment to run the integration and system tests.

The development environment has been a GitHub-hosted `ubuntu-latest` runner since ADR-002. Every pull request and
every push to `main` starts the whole Compose stack there with throwaway secrets, probes it, runs the end-to-end
journeys, the broker isolation check and the system tests (`tests/system`), and tears it down. The only
self-hosted runner is the one on the production VM (ADR-006), and it runs only the `deploy-production` job, for
pushes to `main`. That job deploys; it does not test candidates.

The team has one machine of its own: the production VM, an Ubuntu 22.04 LTS VM with 4 CPUs, 8 GB of RAM and a
25 GB disk, hosted by DEI and reachable only through DEI's VPN. Its disk already filled up once with production
images alone (#109). Between 14 November and 11 December the pipeline ran about 400 times for pull requests, often
several at once.

This deviation was in place from ADR-002 on but was never recorded. This ADR records it.

## Decision

1. **The development environment stays on GitHub-hosted runners.** The `container-build-and-deploy-check` job and
   the jobs before it keep `runs-on: ubuntu-latest`. Integration and system validation (NFR-CI-04) and the
   automatic development deployment (NFR-CI-05) run there, on every pull request and every push to `main`.
2. **The self-hosted runner stays on the production VM and runs only the production deploy.** No pull request job
   is sent to it.
3. **NFR-CI-08 is not met as written**, and the deviation is accepted for this delivery. It is listed as a
   deviation wherever the requirement is reported.

## Consequences

- **Every run starts from a clean machine.** No containers, volumes, images or build cache carry over from one
  run to the next, so a run cannot pass because of what an earlier one left behind.
- **Pull requests run in parallel**, one runner each, with no queue behind a single host, and nobody has to keep a
  development host registered, online, patched and with free disk.
- **Unreviewed code never runs on the production host.** Pull request jobs run code that no one has approved yet.
  On the VM it would run next to production's `.env`, which holds the token signing key and the broker passwords
  (ADR-008).
- **The pipeline depends on GitHub's hosted minutes.** When a billing block stopped every job on 2026-12-09, the
  development deployment stopped too, and with it every merge and deploy. A self-hosted development runner would
  have had the same gate in front of it, since the production deploy needs the development job to pass.
- **The development host is not the production host.** The runner image GitHub provides differs from the VM, so a
  fault that depends on the host first shows in production. The deploy's probes and its rollback to the last
  healthy commit (ADR-006) cover that case.

## Alternatives

- **Self-hosted runner on the production VM for pull request jobs:** rejected. Each run starts a full second stack
  with the same published ports as production (8080, 8000 to 8002 and 3000), so it could not start beside
  production without a second set of ports. It would also take memory and disk from production on a 4 CPU, 8 GB,
  25 GB VM, run unapproved code next to the production secrets, and queue every pull request behind one host.
- **A second VM as a self-hosted development runner:** meets NFR-CI-08 as written. It needs a second host, its
  upkeep and cleanup between runs, and it still queues runs unless several runners are registered. Revisit if the
  project gets a second VM.
- **A self-hosted runner on a team member's computer:** rejected. Runs would wait whenever that computer is off,
  and they would run on a machine the rest of the team cannot maintain.
