import pytest

from ticketing.tests.run import require_dependencies


def test_nfr_tst_02_full_suite_requires_real_postgres():
    with pytest.raises(ValueError, match="Real PostgreSQL"):
        require_dependencies(None, "http://127.0.0.1:1")


def test_nfr_tst_03_full_suite_requires_deployed_service():
    with pytest.raises(ValueError, match="deployed HTTP"):
        require_dependencies("postgresql://unused", None)
