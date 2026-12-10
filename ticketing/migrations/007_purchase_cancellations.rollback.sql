LOCK TABLE purchase_cancellations IN ACCESS EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM purchase_cancellations) THEN
        RAISE EXCEPTION 'Cannot remove recorded purchase cancellations';
    END IF;
END;
$$;

DROP TABLE purchase_cancellations;
