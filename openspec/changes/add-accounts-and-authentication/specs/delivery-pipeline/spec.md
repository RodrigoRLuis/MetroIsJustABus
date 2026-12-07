# Spec Delta

## MODIFIED Requirements

### Requirement: Development Environment Deployment and Validation
The pipeline SHALL deploy the containerized services into an isolated development execution environment and verify their availability through automated health check probes. The development deployment SHALL run with an access-token key pair generated for that deployment alone, never with key material from the repository or the committed example configuration.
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
