## ADDED Requirements

### Requirement: Lines and stops on separate tabs

The web application SHALL show the line list and the stop list as two tabs of the Lines & Stops screen, linked at `/lines` and `/stops` in equal halves spanning the content column, marking the open tab as the current page and reading stops only on the Stops tab.
Implements: FR-INF-01, FR-INF-03, NFR-USA-01

#### Scenario: Passenger switches to the Stops tab

- **WHEN** a passenger opens Lines & Stops and selects the Stops tab
- **THEN** the address becomes `/stops`, the Stops tab is marked as the current page, and the stop search and list are shown without the line list

#### Scenario: Stops read only on their tab

- **WHEN** a passenger opens `/lines`
- **THEN** the client reads the lines and does not call `GET /api/v1/stops`

#### Scenario: Primary navigation stays on Lines & Stops

- **WHEN** a passenger is on `/stops` or on a line, stop or trip screen
- **THEN** the primary navigation's Lines & Stops link is highlighted

### Requirement: Line and stop lists as tables

The web application SHALL show the lines (Code, Line, Disruptions) and the stops (Stop, Disruptions) as tables, the name linking to the item's screen, a note of the disruptions affecting the item, a stop's including its lines', naming the types and starting "Planned:" when none is active, and rows of one height, with no link to the disruptions screen.
Implements: FR-INF-01, FR-INF-03, FR-INF-07, NFR-USA-01, NFR-USA-02

#### Scenario: Passenger opens the Lines tab

- **WHEN** a passenger opens `/lines`
- **THEN** each line is a row with its code as the row header, its name linking to `/lines/{id}`, and "Diversion, Delay" in the Disruptions column when an active diversion and a delay affect it, and the screen has no "See all disruptions" link

#### Scenario: Passenger opens the Stops tab

- **WHEN** a passenger opens `/stops`, a planned diversion affects Santos, and an active delay affects line 3, which serves Santos and Alcântara
- **THEN** Santos is a row with its name as the row header and link and "Diversion, Delay" in the Disruptions column, and Alcântara shows "Delay"

#### Scenario: Line data unavailable

- **WHEN** the lines cannot be read on the Stops tab
- **THEN** each stop shows only its own disruptions, Santos "Planned: Diversion"

#### Scenario: Long names

- **WHEN** a line or stop name is longer than two lines of its column
- **THEN** it ends in "…" after two lines, its link keeps the whole name, and its row is as tall as the others

#### Scenario: Passenger searches lines

- **WHEN** a passenger searches the lines for a code or for words of a name
- **THEN** only the matching rows are listed, found in the browser as the lines endpoint has no name filter

### Requirement: Disruptions filtered by a time window

The web application SHALL let a passenger narrow the Disruptions screen to the disruptions starting in a period, with From and To day fields and optional time fields in Lisbon time, a day alone meaning its 00:00 for From and its end for To, either end open, applied with the words on Search or Enter.
Implements: FR-INF-08, NFR-DAT-03, NFR-USA-01

#### Scenario: From day alone

- **WHEN** a passenger types only 11 December in From and presses Enter, with disruptions starting on 10 and 11 December
- **THEN** only those starting on 11 December or later are listed; those that began on the 10th are left out, though still in effect

#### Scenario: To day alone

- **WHEN** a passenger types only 10 December in To and selects Search
- **THEN** only the disruptions starting by the end of 10 December are listed

#### Scenario: Applied on Search

- **WHEN** a passenger changes a day without selecting Search or pressing Enter
- **THEN** the list does not change

#### Scenario: End before start

- **WHEN** the To field is earlier than the From field and the passenger searches
- **THEN** a status says the period ends before it starts, and the time fields filter nothing
