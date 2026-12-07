-- Schedules and template trips (TD-003, TD-004, TD-005, TD-006, TD-009).
-- btree_gist and intarray ship with postgres:17-alpine; they let one exclusion constraint compare line,
-- priority, date window and days of week of published schedules.
CREATE EXTENSION btree_gist;
CREATE EXTENSION intarray;

CREATE TABLE schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    line_id UUID NOT NULL REFERENCES lines (id),
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    days_of_week INTEGER[] NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NOT NULL,
    priority INTEGER NOT NULL DEFAULT 0,
    outdated BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT schedules_id_line_key UNIQUE (id, line_id),
    CONSTRAINT schedules_name_check CHECK (btrim(name) <> ''),
    CONSTRAINT schedules_status_check CHECK (status IN ('draft', 'published', 'withdrawn')),
    -- ISO days 1 (Monday) to 7 (Sunday), at least one, no NULLs (intarray rejects NULL elements).
    CONSTRAINT schedules_days_of_week_check CHECK (
        cardinality(days_of_week) >= 1
        AND array_position(days_of_week, NULL) IS NULL
        AND days_of_week <@ ARRAY[1, 2, 3, 4, 5, 6, 7]
    ),
    -- valid_to is required and the window is at most 90 days (TD-003).
    CONSTRAINT schedules_window_check CHECK (valid_to >= valid_from AND valid_to - valid_from < 90),
    CONSTRAINT schedules_priority_check CHECK (priority >= 0),
    -- Two published schedules of one line with the same priority must not share a day (TD-004).
    CONSTRAINT schedules_published_no_overlap EXCLUDE USING gist (
        line_id WITH =,
        priority WITH =,
        daterange(valid_from, valid_to, '[]') WITH &&,
        days_of_week gist__int_ops WITH &&
    ) WHERE (status = 'published')
);

-- The line's stop sequence as it was when the schedule was created (TD-005).
CREATE TABLE schedule_stops (
    schedule_id UUID NOT NULL REFERENCES schedules (id),
    sequence INTEGER NOT NULL,
    stop_id UUID NOT NULL REFERENCES stops (id),
    PRIMARY KEY (schedule_id, sequence),
    CONSTRAINT schedule_stops_sequence_check CHECK (sequence >= 1)
);

-- Template trips: "07:15 on line 3, Monday to Friday" (TD-002). Capacity is planned here (TD-009).
CREATE TABLE schedule_trips (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    schedule_id UUID NOT NULL REFERENCES schedules (id),
    capacity INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT schedule_trips_id_schedule_key UNIQUE (id, schedule_id),
    CONSTRAINT schedule_trips_capacity_check CHECK (capacity > 0)
);

-- Template stop times in minutes after the service day's local midnight, 00:00 to 47:59 (TD-006). Each
-- refers to a stop of its own schedule's copied sequence.
CREATE TABLE schedule_trip_stop_times (
    schedule_trip_id UUID NOT NULL,
    schedule_id UUID NOT NULL,
    sequence INTEGER NOT NULL,
    local_minutes INTEGER NOT NULL,
    PRIMARY KEY (schedule_trip_id, sequence),
    FOREIGN KEY (schedule_trip_id, schedule_id) REFERENCES schedule_trips (id, schedule_id),
    FOREIGN KEY (schedule_id, sequence) REFERENCES schedule_stops (schedule_id, sequence),
    CONSTRAINT schedule_trip_stop_times_local_minutes_check CHECK (local_minutes BETWEEN 0 AND 2879)
);

CREATE INDEX schedules_line_id_idx ON schedules (line_id);
CREATE INDEX schedule_trips_schedule_id_idx ON schedule_trips (schedule_id);
