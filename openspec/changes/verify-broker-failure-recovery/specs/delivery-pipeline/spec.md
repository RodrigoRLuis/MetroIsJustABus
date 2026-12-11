## ADDED Requirements

### Requirement: Failure and recovery tests run on every development deployment

The development deployment SHALL run the broker failure and recovery tests on the stack it deployed, on every run, after its readiness probes, smoke checks and broker access checks and before teardown. A failing test SHALL fail the run. The tests SHALL be skipped, not failed, wherever no disposable stack is configured for them.

Implements: NFR-TST-06, NFR-TST-02, NFR-AVL-02

#### Scenario: Recovery verified on each run

- **WHEN** the development deployment's stack is healthy and its checks have passed
- **THEN** the pipeline runs the failure and recovery tests against that stack
- **AND** the run succeeds only if they all pass.

#### Scenario: A recovery test fails

- **WHEN** an event is not delivered within its deadline after recovery, or a function fails while the broker is down
- **THEN** the run fails, naming the test
- **AND** the logs of `rabbitmq`, `core-worker`, `ticketing` and `notification-worker` are shown, without any secret value.

#### Scenario: No stack configured

- **WHEN** the test suite runs without the Compose command of a disposable stack, as in `make test` or the backend job
- **THEN** the failure and recovery tests are reported as skipped and stop no container.
