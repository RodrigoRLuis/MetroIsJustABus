-- depends: 004_ticket_type_creation_requests
ALTER TABLE validations ADD COLUMN submitted_at TIMESTAMPTZ;
