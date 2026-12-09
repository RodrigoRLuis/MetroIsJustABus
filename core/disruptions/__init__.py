"""Disruptions: the public read (FR-INF-07, FR-INF-08), and the staff writes, list and read of
FEAT-CORE-06 (FR-DIS-01 to FR-DIS-07, FR-HIS-02): handlers (api), service, repository, and the pure
effects function that the trip planner applies to every trip (effects). The staff list holds every
status, filtered by status, line, stop and a period its window overlaps, newest first in keyset
pages. Trip writes stay in core/schedules/planner.py."""
