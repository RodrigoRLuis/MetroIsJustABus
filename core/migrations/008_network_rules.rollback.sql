ALTER TABLE stops
    ALTER COLUMN longitude DROP NOT NULL,
    ALTER COLUMN latitude DROP NOT NULL,
    DROP CONSTRAINT stops_name_trimmed_check;

ALTER TABLE lines
    DROP CONSTRAINT lines_name_trimmed_check,
    DROP CONSTRAINT lines_code_trimmed_check;

DROP INDEX lines_code_lower_key;
