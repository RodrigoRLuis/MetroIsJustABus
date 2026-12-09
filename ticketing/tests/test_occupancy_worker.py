from datetime import datetime
from threading import Event
from unittest.mock import Mock, call

from ticketing import occupancy_worker
from ticketing.occupancy_service import OccupancyProjector


def test_fr_occ_02_worker_retries_after_unexpected_scan_failure(monkeypatch, caplog):
    stopped = Mock(spec=Event)
    stopped.is_set.side_effect = [False, False, True]
    projector = Mock(spec=OccupancyProjector)
    projector.project_batch.side_effect = [TypeError("unexpected failure"), None]
    monkeypatch.setattr(occupancy_worker, "OccupancyProjector", Mock(return_value=projector))

    instant = datetime.fromisoformat("2026-12-08T12:00:00Z")
    occupancy_worker.project_occupancy("unused", stopped, lambda: instant)

    assert projector.project_batch.call_count == 2
    assert projector.project_terminals.call_args_list == [call(instant), call(instant)]
    assert stopped.wait.call_args_list == [call(1), call(1)]
    assert "Occupancy projection scan failed (TypeError)" in caplog.text
