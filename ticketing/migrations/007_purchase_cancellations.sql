-- depends: 006_terminal_alighting

CREATE TABLE purchase_cancellations (
    purchase_id UUID PRIMARY KEY REFERENCES purchases (purchase_id),
    cancelled_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reference TEXT NOT NULL CHECK (char_length(btrim(reference)) BETWEEN 1 AND 128)
);

REVOKE INSERT, UPDATE, DELETE ON purchase_cancellations FROM ticketing_app;
