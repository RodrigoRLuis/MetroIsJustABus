-- Disruptions keep the scope the operator declared; core applies the effects to trips (TD-008). Status is
-- derived from starts_at, resolved_at and withdrawn_at, so no scheduler is needed (FR-DIS-07).
CREATE TABLE disruptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    type TEXT NOT NULL,
    description TEXT NOT NULL,
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NULL,
    resolved_at TIMESTAMPTZ NULL,
    withdrawn_at TIMESTAMPTZ NULL,
    delay_minutes INTEGER NULL,
    delay_from_sequence INTEGER NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT disruptions_type_check CHECK (type IN ('delay', 'cancellation', 'diversion')),
    CONSTRAINT disruptions_description_check CHECK (btrim(description) <> ''),
    CONSTRAINT disruptions_window_check CHECK (ends_at IS NULL OR ends_at > starts_at),
    CONSTRAINT disruptions_single_closure_check CHECK (resolved_at IS NULL OR withdrawn_at IS NULL),
    -- Delay fields are required for a delay and absent otherwise.
    CONSTRAINT disruptions_delay_fields_check CHECK (
        (type = 'delay') = (delay_minutes IS NOT NULL AND delay_from_sequence IS NOT NULL)
        AND (type = 'delay' OR (delay_minutes IS NULL AND delay_from_sequence IS NULL))
    ),
    CONSTRAINT disruptions_delay_minutes_check CHECK (delay_minutes > 0),
    CONSTRAINT disruptions_delay_from_sequence_check CHECK (delay_from_sequence >= 1)
);

CREATE TABLE disruption_lines (
    disruption_id UUID NOT NULL REFERENCES disruptions (id),
    line_id UUID NOT NULL REFERENCES lines (id),
    PRIMARY KEY (disruption_id, line_id)
);

CREATE TABLE disruption_stops (
    disruption_id UUID NOT NULL REFERENCES disruptions (id),
    stop_id UUID NOT NULL REFERENCES stops (id),
    alternative_stop_id UUID NULL REFERENCES stops (id),
    PRIMARY KEY (disruption_id, stop_id),
    CONSTRAINT disruption_stops_alternative_check
        CHECK (alternative_stop_id IS NULL OR alternative_stop_id <> stop_id)
);

CREATE TABLE disruption_trips (
    disruption_id UUID NOT NULL REFERENCES disruptions (id),
    trip_id UUID NOT NULL REFERENCES trips (id),
    PRIMARY KEY (disruption_id, trip_id)
);

CREATE INDEX disruption_lines_line_id_idx ON disruption_lines (line_id);
CREATE INDEX disruption_stops_stop_id_idx ON disruption_stops (stop_id);
CREATE INDEX disruption_trips_trip_id_idx ON disruption_trips (trip_id);
