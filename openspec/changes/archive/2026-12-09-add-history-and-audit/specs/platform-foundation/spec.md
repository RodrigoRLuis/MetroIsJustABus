# Spec Delta

## MODIFIED Requirements

### Requirement: Trip read endpoints

Core SHALL serve `GET /api/v1/trips/{trip_id}` and `GET /api/v1/trips` without requiring authentication,
returning trips as snapshots that conform to the Trip schema. The list SHALL filter by `line_id`, a service-day
range, `updated_since` and `stop_id` (trips with a stop time at that stop), and SHALL return pages through an
opaque cursor in a stable order.

Implements: NFR-COM-01, NFR-COM-03, FR-HIS-02

#### Scenario: Trip found

- **GIVEN** a stored trip
- **WHEN** a client without an `Authorization` header requests `GET /api/v1/trips/{trip_id}`
- **THEN** core answers `200` with the Trip snapshot: `trip_id`, `line_id`, `schedule_id`, `service_day`,
  `status`, `capacity`, `updated_at` and `stops` ordered by `sequence`
- **AND** each stop has `sequence`, `stop_id`, `local_time`, `scheduled_at`, `expected_at`, `not_served` and
  `alternative_stop_id`.

#### Scenario: Trip not found

- **WHEN** a client requests a well-formed `trip_id` that core does not hold
- **THEN** core answers `404` with error code `TRIP_NOT_FOUND`.

#### Scenario: Malformed request

- **WHEN** a client sends a `trip_id` or `stop_id` that is not a UUID, a service day that is not a date, or a
  cursor that core did not issue
- **THEN** core answers `400` with error code `VALIDATION_ERROR`.

#### Scenario: Trips of a line and service-day range

- **WHEN** a client requests `GET /api/v1/trips` with `line_id`, `service_day_from` and `service_day_to`
- **THEN** core returns only trips of that line whose service day lies in that inclusive range.

#### Scenario: Trips at a stop over a service-day range

- **GIVEN** stop `Rato` is on line `3` and line `7`, and trips of both lines ran on `2026-12-07` and
  `2026-12-08`
- **WHEN** a client requests `GET /api/v1/trips` with `stop_id` `Rato`, `service_day_from` `2026-12-07` and
  `service_day_to` `2026-12-07`
- **THEN** core returns every trip of service day `2026-12-07` that has a stop time at `Rato`, of both lines and
  in any status, including trips that did not serve `Rato` because of a diversion
- **AND** no trip without a stop time at `Rato`.

#### Scenario: Stop filter on an unknown or deactivated stop

- **WHEN** a client requests `GET /api/v1/trips` with a well-formed `stop_id` that core does not hold, or of a
  deactivated stop
- **THEN** core answers `200` with the trips that have a stop time at it, which is none for an unknown stop.

#### Scenario: Catching up after a gap

- **WHEN** a client requests `GET /api/v1/trips` with `updated_since`
- **THEN** core returns only trips whose `updated_at` is later than that instant, ordered by `updated_at` and
  then `trip_id`
- **AND** following each returned cursor until none is returned yields every such trip exactly once.

#### Scenario: Trip updated while a client pages

- **WHEN** a trip that was already returned on an earlier page is updated while the client is still paging
- **THEN** the trip appears again on a later page with its newer `updated_at`
- **AND** no other trip is skipped.

#### Scenario: Trip running past midnight

- **GIVEN** a trip on service day `2026-10-24` with a stop at local time `24:35`
- **WHEN** a client requests that trip
- **THEN** the trip shows `service_day` `2026-10-24`
- **AND** the stop shows `local_time` `"24:35"` and `scheduled_at` `2026-10-24T23:35:00Z`.

#### Scenario: Trip on a daylight-saving change day

- **GIVEN** a trip on service day `2026-10-25` with stops at local times `00:50` and `01:30`, stored with their
  first occurrence in `Europe/Lisbon`
- **WHEN** a client requests that trip
- **THEN** the stops show `scheduled_at` `2026-10-24T23:50:00Z` and `2026-10-25T00:30:00Z`
- **AND** every instant in the response is in UTC and `scheduled_at` never decreases along the stops.

#### Scenario: Core database unavailable

- **WHEN** core cannot reach its database while serving a trip request
- **THEN** core answers `503` with error code `DEPENDENCY_UNAVAILABLE` within its request timeout.
