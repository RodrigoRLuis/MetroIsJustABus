# Ticketing delta

## ADDED Requirements

### Requirement: Incomplete purchases have a definitive manual outcome

Ticketing SHALL let authorised deployment operators cancel incomplete purchases after verifying that no ticket was issued and no payment was taken. It SHALL retain the original purchase and key, record the cancellation once, and replay the recorded outcome for the same authenticated account, key and type.
Implements: FR-TKT-05, NFR-COM-06, NFR-REL-01

#### Scenario: An existing intent needs reconciliation
- **WHEN** a passenger retries a pending purchase or a completed purchase without a ticket which has no recorded cancellation
- **THEN** Ticketing returns 503 `PURCHASE_RECONCILIATION_REQUIRED` without simulating payment or issuing a ticket.

#### Scenario: Verified cancellation
- **WHEN** an authorised operator confirms that no payment was taken and the incomplete purchase has no ticket
- **THEN** Ticketing records one cancellation with its time and operational reference and retains the original purchase and key.
- **AND** repeated or concurrent cancellation requests cannot replace the original record.
- **AND** retrying the same account, key and type returns 422 `PURCHASE_CANCELLED` without simulating payment or issuing a ticket.

#### Scenario: Cancellation would be unsafe
- **WHEN** the purchase is missing, a ticket exists, payment clearance is absent, or the purchase already has a committed decline
- **THEN** the operator action changes nothing.

#### Scenario: Account and operator boundaries
- **WHEN** a different passenger submits the same purchase key
- **THEN** they receive only the outcome of their own intent.
- **WHEN** a passenger or ordinary staff caller attempts to invoke reconciliation over HTTP
- **THEN** no reconciliation operation is available to them.

#### Scenario: Database unavailable during reconciliation
- **WHEN** the reconciliation transaction cannot commit
- **THEN** any prior state stays intact and the operator can safely retry.

### Requirement: Web distinguishes manual reconciliation from a temporary failure

Web SHALL keep the pending intent when Ticketing indicates reconciliation is needed and distinguish that case from a transient failure. It SHALL clear the saved intent once the same purchase returns a definitive cancellation.
Implements: FR-TKT-05, NFR-COM-06

#### Scenario: Operator review required
- **WHEN** a purchase answers 503 `PURCHASE_RECONCILIATION_REQUIRED`
- **THEN** Web explains that the outcome needs review and offers a manual retry with the same account, key and type.
- **AND** other purchases stay blocked until a definitive outcome.

#### Scenario: Original intent cancelled
- **WHEN** retrying the original intent answers 422 `PURCHASE_CANCELLED`
- **THEN** Web displays the cancellation, clears the saved intent and allows a new purchase with a fresh key.

#### Scenario: Temporary failure while waiting
- **WHEN** a retry gets a generic dependency error or times out
- **THEN** the intent stays saved and no automatic retry or new purchase occurs.
