from concurrent.futures import Future
from unittest.mock import Mock

import psycopg
import pytest

from ticketing.repositories.connection import close_late_connection, connect


def test_fr_tkt_02_connection_capacity_is_bounded():
    slots, executor = Mock(), Mock()
    slots.acquire.return_value = False
    with pytest.raises(psycopg.OperationalError):
        connect("unused", slots=slots, executor=executor)
    executor.submit.assert_not_called()


def test_fr_tkt_02_connection_deadline_closes_late_result():
    future, slots, executor = Mock(), Mock(), Mock()
    callbacks = []
    future.add_done_callback.side_effect = callbacks.append
    future.result.side_effect = TimeoutError()
    executor.submit.return_value = future
    with pytest.raises(psycopg.OperationalError, match="deadline"):
        connect("unused", slots=slots, executor=executor)
    future.result.assert_called_once_with(timeout=1)
    late = Future()
    connection = Mock()
    late.set_result(connection)
    for callback in callbacks:
        callback(late)
    slots.release.assert_called_once()
    connection.close.assert_called_once()


def test_fr_tkt_02_cancelled_or_failed_connect_has_no_leaked_connection():
    failed, cancelled = Future(), Future()
    failed.set_exception(psycopg.OperationalError())
    cancelled.cancel()
    close_late_connection(failed)
    close_late_connection(cancelled)
