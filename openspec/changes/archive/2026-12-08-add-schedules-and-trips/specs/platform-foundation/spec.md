# Spec Delta

## ADDED Requirements

### Requirement: A started trip keeps its scheduled times

Core SHALL change the stop sequence, local times or `scheduled_at` of a trip only while its first stop's
`expected_at` is after now, and only by recomputing them from the trip's departure and its line's current stops
and travel times, keeping the trip's `trip_id`, service day and capacity. Once the trip has started, they SHALL
never change.

Implements: FR-NET-07, NFR-DAT-03, FR-HIS-01

#### Scenario: Line edited while a trip is running

- **GIVEN** a `scheduled` trip whose first stop's `expected_at` is before now
- **WHEN** staff change the stops or travel times of its line
- **THEN** the trip's stops, local times, `scheduled_at` and `updated_at` are unchanged.

#### Scenario: Past trips keep their history

- **GIVEN** a trip of service day `2026-12-07` that ended
- **WHEN** its line is edited on `2026-12-08`
- **THEN** reading the trip returns the stops and times it ran with.

#### Scenario: Trip not yet started

- **GIVEN** a `scheduled` trip whose first stop's `expected_at` is after now
- **WHEN** staff change the travel times of its line
- **THEN** the trip keeps its `trip_id`, service day and capacity, gets new `scheduled_at` values and a later
  `updated_at`
- **AND** `scheduled_at` never decreases along its stops.
