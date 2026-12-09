-- A passenger's notification time windows (add-notification-time-windows, TD-002, TD-005). Days and times are
-- read on the Europe/Lisbon wall clock. A passenger without rows has no restriction. Account ids come from core,
-- so there is no foreign key (NFR-ARC-04), and there is none to notification_preferences either: a passenger may
-- set windows without storing event types.

-- A CHECK constraint cannot hold a subquery, so the rule for day lists is a function: one to seven known days,
-- no NULL and no repetition.
CREATE FUNCTION notification_days_valid(days TEXT[]) RETURNS BOOLEAN
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT cardinality(days) BETWEEN 1 AND 7
        AND days <@ ARRAY['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']::TEXT[]
        AND cardinality(days) = (SELECT count(DISTINCT day) FROM unnest(days) AS day)
$$;

CREATE TABLE notification_time_windows (
    account_id UUID NOT NULL,
    -- The order the passenger sent the windows in, from 0: at most 10 windows.
    position SMALLINT NOT NULL,
    days TEXT[] NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    -- Also the index for an account's windows, read when it is matched and when it reads them.
    CONSTRAINT notification_time_windows_pkey PRIMARY KEY (account_id, position),
    CONSTRAINT notification_time_windows_position_check CHECK (position BETWEEN 0 AND 9),
    CONSTRAINT notification_time_windows_days_check CHECK (notification_days_valid(days)),
    -- Whole minutes, as the API's HH:MM.
    CONSTRAINT notification_time_windows_minutes_check
        CHECK (EXTRACT(SECOND FROM start_time) = 0 AND EXTRACT(SECOND FROM end_time) = 0)
);
