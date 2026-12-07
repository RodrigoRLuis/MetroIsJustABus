-- depends: 003_ticketing_domain
CREATE TABLE ticket_type_creation_requests (
    staff_id UUID NOT NULL,
    key_digest BYTEA NOT NULL,
    ticket_type_id UUID NOT NULL REFERENCES ticket_types,
    payload JSONB NOT NULL,
    response JSONB NOT NULL,
    PRIMARY KEY (staff_id, key_digest)
);
REVOKE UPDATE, DELETE ON ticket_type_creation_requests FROM ticketing_app;
