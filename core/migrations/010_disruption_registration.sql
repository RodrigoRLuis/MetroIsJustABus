-- Disruption registration (add-disruption-management). Additive, nullable or defaulted, so the previous
-- release, which never writes disruptions, keeps working.

-- TD-009: request_hash is the SHA-256 of the canonical JSON of the validated body. A repeat with the same
-- key and the same hash returns the first result; the same key with another hash is a conflict. Keys are
-- global, not per staff account, because disruptions do not record their author.
-- TD-011: trips_named tells a disruption whose disruption_trips are the trips staff named (a delay, a
-- cancellation by trips) from one whose disruption_trips are the trips it matched (a diversion, a
-- cancellation by lines): only the latter covers trips generated later.
ALTER TABLE disruptions
    ADD COLUMN idempotency_key TEXT NULL,
    ADD COLUMN request_hash TEXT NULL,
    ADD COLUMN trips_named BOOLEAN NOT NULL DEFAULT false,
    ADD CONSTRAINT disruptions_idempotency_pair_check
        CHECK ((idempotency_key IS NULL) = (request_hash IS NULL)),
    ADD CONSTRAINT disruptions_idempotency_key_key UNIQUE (idempotency_key);

-- A delay always names its trip, so a delay stored before this migration (a local stack seeded with
-- disruptions) gets trips_named before the check that requires it.
UPDATE disruptions SET trips_named = true WHERE type = 'delay';

ALTER TABLE disruptions
    ADD CONSTRAINT disruptions_trips_named_check CHECK (
        (type <> 'delay' OR trips_named) AND (type <> 'diversion' OR NOT trips_named)
    );
