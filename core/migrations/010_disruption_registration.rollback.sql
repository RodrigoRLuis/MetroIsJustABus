-- The keys only guard retries of registrations already answered, and the previous release does not apply
-- disruption effects, so dropping these columns loses no disruption.
ALTER TABLE disruptions
    DROP CONSTRAINT disruptions_trips_named_check,
    DROP CONSTRAINT disruptions_idempotency_key_key,
    DROP CONSTRAINT disruptions_idempotency_pair_check,
    DROP COLUMN trips_named,
    DROP COLUMN request_hash,
    DROP COLUMN idempotency_key;
