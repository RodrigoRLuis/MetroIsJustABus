-- Network (TD-005, TD-016): stops and lines are deactivated, never deleted. Columns follow the Stop and
-- Line schemas in contracts/schemas/.
CREATE TABLE stops (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    latitude NUMERIC(9, 6) NULL,
    longitude NUMERIC(9, 6) NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT stops_name_check CHECK (btrim(name) <> ''),
    CONSTRAINT stops_status_check CHECK (status IN ('active', 'deactivated')),
    CONSTRAINT stops_latitude_check CHECK (latitude BETWEEN -90 AND 90),
    CONSTRAINT stops_longitude_check CHECK (longitude BETWEEN -180 AND 180)
);

CREATE TABLE lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT lines_code_key UNIQUE (code),
    CONSTRAINT lines_code_check CHECK (btrim(code) <> ''),
    CONSTRAINT lines_name_check CHECK (btrim(name) <> ''),
    CONSTRAINT lines_status_check CHECK (status IN ('active', 'deactivated'))
);

-- The current stop sequence of a line; schedules copy it when they are created (TD-005).
CREATE TABLE line_stops (
    line_id UUID NOT NULL REFERENCES lines (id),
    sequence INTEGER NOT NULL,
    stop_id UUID NOT NULL REFERENCES stops (id),
    PRIMARY KEY (line_id, sequence),
    CONSTRAINT line_stops_sequence_check CHECK (sequence >= 1)
);

CREATE INDEX line_stops_stop_id_idx ON line_stops (stop_id);
