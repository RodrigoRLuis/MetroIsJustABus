-- Network consistency rules of add-network-management (TD-005, TD-006). Additive for the previous
-- release, which never writes stops or lines.

-- Line codes are stored as entered ("15E") but unique regardless of case. lines_code_key of 004 stays:
-- it rejects nothing this index allows, and dropping it would be a removal for a later release.
CREATE UNIQUE INDEX lines_code_lower_key ON lines (lower(code));

-- Core trims input before writing; these stop any other writer from storing surrounding spaces.
ALTER TABLE lines
    ADD CONSTRAINT lines_code_trimmed_check CHECK (code = btrim(code)),
    ADD CONSTRAINT lines_name_trimmed_check CHECK (name = btrim(name));

-- Every stop has a position for the staff and passenger screens.
ALTER TABLE stops
    ADD CONSTRAINT stops_name_trimmed_check CHECK (name = btrim(name)),
    ALTER COLUMN latitude SET NOT NULL,
    ALTER COLUMN longitude SET NOT NULL;
