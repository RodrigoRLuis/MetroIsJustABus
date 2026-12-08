## ADDED Requirements

### Requirement: Schedule rows named by their own stop

The web application SHALL name each row of a line's schedule by the `stop_id` of that row's template stop times, ordering the rows by `sequence`, and SHALL NOT use the line's current stop sequence to name them.
Implements: FR-INF-04, FR-INF-05

#### Scenario: Rows follow the timetable's stops

- **WHEN** the timetable for a date returns template stop times with `sequence` and `stop_id`
- **THEN** each row shows the name of its `stop_id`, in `sequence` order, with the disruption highlight of that stop

#### Scenario: Line changed between the two reads

- **WHEN** the line read returns a different stop at a `sequence` than the timetable, or no stop at that `sequence`
- **THEN** the row is still named by the timetable's `stop_id`, never by the line read and never as `#<sequence>`

#### Scenario: Stop visited twice

- **WHEN** a circular or out-and-back line has the same `stop_id` at two sequences
- **THEN** the schedule shows two rows named after that stop, each with its own times

#### Scenario: Stop names unavailable

- **WHEN** `GET /api/v1/stops` fails while the timetable loads
- **THEN** each row reads that the stop name is not available, and the times are still shown
