# ADR-001: Platform Foundation Boundaries

- Status: Proposed
- Date: 2026-11-10

## Context

The project requires independently buildable web, core, ticketing, and notification components,
with component-owned data and explicit HTTP/event contracts.

## Decision

- Web uses React and TypeScript.
- Core, ticketing, and notification use Flask and Python.
- Core, ticketing, and notification each own a separate PostgreSQL database.
- Core publishes durable events through RabbitMQ; ticketing and notification consume separate queues.
- The only synchronous service-to-service call is ticketing backfill to core.
- Each component exposes `/health` and `/version`, uses environment configuration, and propagates
  correlation IDs.

## Consequences

The repository has one consistent backend runtime convention and can be started locally with
independent containers. Feature changes must add contracts and migrations to the owning component;
shared database access and new communication paths require a separate approved ADR.

## Open confirmation

The team must confirm component ownership and the Flask choice for ticketing before approving
implementation for merge.
