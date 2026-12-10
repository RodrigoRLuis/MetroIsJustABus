# Spec Delta

## ADDED Requirements

### Requirement: Each broker client uses its own least-privilege credentials

Each broker client SHALL connect with its own broker user, permitted only the operations it performs: core publishes to `core.events.v1`; ticketing reads `ticketing.core-events.v1`; notification reads `notification.core-events.v1` and publishes to `notification.retry`; the replay tool reads the dead-letter queues and publishes to the default exchange. No client user SHALL configure topology or use the management API.

Implements: NFR-SEC-05, NFR-SEC-02

#### Scenario: Each client performs its own operations

- **GIVEN** a deployed stack with every broker user provisioned
- **WHEN** core publishes an event, ticketing and notification consume their queues, notification schedules a retry, and an operator replays a dead-lettered event
- **THEN** each operation succeeds under that client's own user

#### Scenario: Client refused outside its permissions

- **WHEN** the `core` user consumes from `notification.core-events.v1`, the `ticketing` user publishes to `core.events.v1`, the `notification` user consumes from `ticketing.core-events.v1`, or the `dlq-replay` user publishes to `core.events.v1`
- **THEN** the broker refuses the operation with `ACCESS_REFUSED`
- **AND** no message is published, consumed or removed

#### Scenario: Client cannot change the topology

- **WHEN** any client user declares (other than passively), deletes or binds a queue or exchange, or purges a queue it may not read
- **THEN** the broker refuses the operation with `ACCESS_REFUSED` and the topology and queued messages are unchanged
- **AND** a client may purge only a queue it reads, because the right to read a queue already lets it remove that queue's messages by consuming them

#### Scenario: Client cannot use the management API

- **WHEN** any client user calls the broker's management API
- **THEN** the call is rejected as unauthorized

#### Scenario: Client starts before its user exists or with a wrong password

- **GIVEN** a client whose broker user is missing or whose password does not match
- **WHEN** it connects to the broker
- **THEN** the broker refuses the connection, and the client logs the failure without its password or URL and retries with its usual bounded backoff
- **AND** once the user is provisioned with the matching password, the client connects on its next attempt without losing any event

#### Scenario: Users survive a broker restart

- **WHEN** the broker restarts with its data volume retained
- **THEN** every client user and its permissions are unchanged and each client reconnects with its own credentials

### Requirement: Broker passwords come only from the deployment environment

Each broker user's password SHALL be supplied by the deployment environment and never committed to the repository. The stack SHALL refuse to start a broker client whose password is not set, and broker provisioning SHALL fail, naming the variable but not its value, when any broker password is a placeholder or a client password is not safe to use in a connection URL. Changing a client password and redeploying SHALL rotate it.

Implements: NFR-SEC-02, NFR-DEP-05

#### Scenario: No broker password in the repository

- **WHEN** the repository's committed files are checked
- **THEN** every broker password in the example configuration is a placeholder, and no committed file holds a password or password hash for any broker user

#### Scenario: Client password not set

- **WHEN** the stack is started without the password of one broker client
- **THEN** the stack does not start and the error names the missing variable

#### Scenario: Placeholder or unsafe password

- **WHEN** broker provisioning runs with the administrator or a client password still set to its placeholder, or with a client password shorter than 16 characters or holding a character outside letters, digits, `.`, `_`, `~` and `-`
- **THEN** provisioning exits non-zero, names the variable without printing its value, and no client depends on a half-provisioned broker

#### Scenario: Password rotated

- **GIVEN** a deployed stack
- **WHEN** a client's password is changed in the environment and the stack is redeployed
- **THEN** the client's broker user accepts only the new password and the client reconnects with it

### Requirement: Broker reachable only on its internal network

The broker SHALL publish no port on its host and SHALL be attached only to an internal network shared with its clients, its provisioning step and the metrics collector. No other container and no host outside that network SHALL be able to connect to it.

Implements: NFR-SEC-05, NFR-DEP-05

#### Scenario: Broker not reachable from the host network

- **WHEN** a connection is opened from the host to the broker's AMQP, management or metrics port, on a host address or on the broker's container address
- **THEN** the connection is refused or cannot be routed

#### Scenario: Broker not reachable from containers outside its network

- **WHEN** the web container, the core or notification API, or Grafana tries to connect to the broker
- **THEN** the broker's name does not resolve and no connection is made

#### Scenario: Broker clients and metrics still connected

- **WHEN** the stack is deployed
- **THEN** `core-worker`, ticketing, `notification-worker` and the replay tool connect to the broker, and Prometheus still collects the broker's metrics

### Requirement: The broker keeps its data when it is recreated

The broker SHALL keep a fixed node name, so that its queues, their messages, its users and its permissions survive the recreation of its container, including the recreation caused by moving it to the `broker` network. An environment whose broker ran before the name was fixed SHALL keep its previous node name.

Implements: NFR-REL-04, NFR-REL-02, NFR-DEP-05

#### Scenario: Persistent message survives the move to the broker network

- **GIVEN** a broker started from the Compose file before this change, with a persistent message in `notification.core-events.v1.dlq`
- **WHEN** the stack is deployed with this change and `RABBITMQ_HOSTNAME` set to that broker's hostname
- **THEN** the recreated broker on the `broker` network still holds the message
- **AND** the client users of this change exist besides the administrator.

#### Scenario: Rollback to a commit without the fixed node name

- **GIVEN** the broker runs with a pinned `RABBITMQ_HOSTNAME` and holds a persistent message
- **WHEN** production rolls back to a commit whose Compose file sets no broker hostname
- **THEN** the rolled-back broker has the same hostname and still holds the message.

#### Scenario: Production node name not set

- **WHEN** a production deployment starts and the VM's `.env` has no `RABBITMQ_HOSTNAME`
- **THEN** the deployment fails, naming the variable, before any container or the checkout changes.

#### Scenario: New environment

- **WHEN** a broker without a previous node is started and its container is later recreated
- **THEN** its hostname is `rabbitmq` and its queued persistent messages survive the recreation.
