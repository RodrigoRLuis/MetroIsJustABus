# Principles - MetroIsJustABus

1. NEVER allow cross-account data access. Passenger-specific resources—tickets, validations, subscriptions and
   notifications—MUST always be scoped to the authenticated account.

2. NEVER expose passenger or staff data without authorization. Verify permissions on the server before business logic. The client is
   a hint, not an authority.

3. Operations that touch more than one table use a transaction.

4. Uniqueness rules live in the database (constraints), not only
   in the application.

5. Retries MUST be safe. Repeated purchases, validations, messages and events MUST not issue,
   consume or deliver the same resource more than once.

6. Committed changes MUST not lose their events. Use an explicit mechanism, such as an outbox, for events and notifications
   produced by committed state changes.

7. A failure in notifications or another supporting service MUST not prevent
   unrelated passenger, ticket or operational functionality.

8. The system MUST remain usable when WebSockets or event delivery are
   unavailable, using database reads, polling or manual refresh.

9. Time and history are first-class data. Store timestamps in UTC, preserve historical records, and NEVER change
   historical tickets, validations or trips by silently overwriting past state.

10. Every independently deployable component owns its data.
    Components MUST communicate through versioned APIs or events, NEVER through another component's database.

11. Every remote call has a timeout, bounded retries with backoff, and a defined failure behavior.
    A dependency failure MUST not block unrelated functionality.

12. Interfaces are explicit, versioned contracts.
    Changes MUST be backward-compatible or intentionally coordinated across all consumers.

13. Every component MUST expose structured logs, health information and metrics, including the deployed version and source commit.
    Correlation IDs MUST be preserved across calls and events.

14. Every requirement MUST have traceable, independent verification.
    AI-generated code, tests, designs and infrastructure are evidence to review, not proof of correctness.

15. Deployments MUST be reproducible, use versioned artifacts,
    validate health after release, and provide a documented recovery or rollback path.

16. Changes that affect multiple components MUST update their contracts,
    tests, documentation and deployment configuration before implementation is considered complete.

17. If you are uncertain whether something is in scope, it is not.
