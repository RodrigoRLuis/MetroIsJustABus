-- A schedule's window may span up to one year (TD-009 of add-rolling-trip-generation). The 90-day limit of 005
-- (TD-003 of add-core-schema-and-contracts) existed because publication generated the whole window; it now
-- generates only the 7-day rolling window. 366 service days cover an annual timetable, leap years included, and
-- still reject a mistyped year (FR-NET-05). Compatible with the previous release, which still enforces 90 days in
-- its service and so writes nothing this check rejects.
ALTER TABLE schedules
    DROP CONSTRAINT schedules_window_check,
    ADD CONSTRAINT schedules_window_check CHECK (valid_to >= valid_from AND valid_to - valid_from < 366);
