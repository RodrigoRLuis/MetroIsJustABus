-- Materialised trips with their own copied stop times (TD-002, TD-006, TD-009). Trips are never deleted:
-- a schedule that loses a day withdraws its trips (TD-004), a cancellation cancels them (TD-008).
CREATE TABLE trips (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    schedule_trip_id UUID NOT NULL,
    schedule_id UUID NOT NULL,
    line_id UUID NOT NULL REFERENCES lines (id),
    service_day DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled',
    capacity INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Bumped on every change of the trip or its stop times; orders snapshots and the trip list (TD-014).
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Makes generate_trips idempotent (TD-003).
    CONSTRAINT trips_template_service_day_key UNIQUE (schedule_trip_id, service_day),
    FOREIGN KEY (schedule_trip_id, schedule_id) REFERENCES schedule_trips (id, schedule_id),
    FOREIGN KEY (schedule_id, line_id) REFERENCES schedules (id, line_id),
    CONSTRAINT trips_status_check CHECK (status IN ('scheduled', 'cancelled', 'withdrawn')),
    CONSTRAINT trips_capacity_check CHECK (capacity > 0)
);

CREATE INDEX trips_updated_at_id_idx ON trips (updated_at, id);
CREATE INDEX trips_line_service_day_idx ON trips (line_id, service_day);

-- scheduled_at is computed once at generation in Europe/Lisbon and never changed; delays change only
-- expected_at, diversions only not_served and alternative_stop_id (TD-006, TD-008).
CREATE TABLE trip_stop_times (
    trip_id UUID NOT NULL REFERENCES trips (id),
    sequence INTEGER NOT NULL,
    stop_id UUID NOT NULL REFERENCES stops (id),
    local_minutes INTEGER NOT NULL,
    scheduled_at TIMESTAMPTZ NOT NULL,
    expected_at TIMESTAMPTZ NOT NULL,
    not_served BOOLEAN NOT NULL DEFAULT false,
    alternative_stop_id UUID NULL REFERENCES stops (id),
    PRIMARY KEY (trip_id, sequence),
    CONSTRAINT trip_stop_times_sequence_check CHECK (sequence >= 1),
    CONSTRAINT trip_stop_times_local_minutes_check CHECK (local_minutes BETWEEN 0 AND 2879),
    CONSTRAINT trip_stop_times_alternative_check
        CHECK (alternative_stop_id IS NULL OR (not_served AND alternative_stop_id <> stop_id))
);

CREATE INDEX trip_stop_times_stop_expected_idx ON trip_stop_times (stop_id, expected_at);
