# Spec Delta

## MODIFIED Requirements

### Requirement: Development Environment Deployment and Validation
The pipeline SHALL deploy the containerized services into an isolated development execution environment and verify their availability through automated health check probes. The development deployment SHALL run with an access-token key pair and broker passwords generated for that deployment alone, never with key material or passwords from the repository or the committed example configuration.
Implements: NFR-DEP-02, NFR-DEP-04, NFR-DEP-06, NFR-SEC-02, NFR-DEP-05

#### Scenario: Development deployment starts and passes readiness probes
- **WHEN** application containers are started in the development environment
- **THEN** HTTP requests to `GET /health` and `GET /version` on each backend service return status 200 within a bounded timeout
- **AND** failure of any service to become healthy marks the deployment as unsuccessful

#### Scenario: Signing keys generated for each deployment
- **WHEN** the pipeline deploys to the development environment
- **THEN** it generates a fresh RSA key pair for that run, core receives its `JWT_PRIVATE_KEY`, and ticketing and notification receive its `JWT_PUBLIC_KEY`, without the key being printed or stored after the run
- **AND** after the health probes pass, a smoke check registers a passenger, logs in and reads `GET /api/v1/accounts/me` with the issued token, and the deployment is unsuccessful if any of these fails

#### Scenario: Signing key missing or invalid
- **WHEN** core is started in the development environment without a valid `JWT_PRIVATE_KEY`
- **THEN** core does not become healthy and the deployment is marked unsuccessful
- **AND** the pipeline output names the missing or invalid `JWT_PRIVATE_KEY` without printing any secret value

#### Scenario: Broker passwords generated for each deployment
- **WHEN** the pipeline deploys to the development environment
- **THEN** it generates a fresh password for the broker administrator and for each broker client for that run, masked in the run's output and gone with the runner
- **AND** the placeholders in the committed example configuration are never used by the deployed broker

#### Scenario: Broker access checked after deployment
- **WHEN** the development deployment's health probes have passed
- **THEN** the pipeline checks that the broker refuses a client user outside its permissions, and that the broker is unreachable from the host and from a container outside the broker's network
- **AND** the deployment is unsuccessful if any of these checks finds the broker reachable or a permission granted

## ADDED Requirements

### Requirement: Separate development and production brokers

The development and production environments SHALL each run their own broker, with their own data and their own credentials. The production deployment SHALL read broker passwords only from the production host's environment file, and SHALL be unsuccessful, and rolled back, when one of them is missing.

Implements: NFR-DEP-02, NFR-DEP-05, NFR-SEC-02

#### Scenario: Environments share no broker, data or credentials

- **WHEN** a commit is deployed to development and then to production
- **THEN** each environment's broker runs on its own host with its own data volume, and no broker password of one environment is used in the other

#### Scenario: Production broker password missing

- **GIVEN** a production environment file without one of the broker client passwords
- **WHEN** a commit is deployed to production
- **THEN** the deployment is marked unsuccessful without printing any secret value
- **AND** the stack is rolled back to the last healthy commit

#### Scenario: Development data discarded

- **WHEN** a development deployment ends
- **THEN** its broker, users and queued messages are removed with it, and the production broker is unaffected
