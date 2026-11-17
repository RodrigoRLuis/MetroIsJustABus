from unittest.mock import Mock, patch

import pytest

from ticketing.start import main


def test_nfr_dep_08_migration_failure_prevents_http_startup():
    with patch("ticketing.start.DatabaseConfig.from_environment", return_value=Mock(url="test")):
        with patch("ticketing.start.migrate", side_effect=ValueError("checksum drift")):
            with patch("ticketing.start.create_app") as factory:
                with pytest.raises(ValueError):
                    main()
    factory.assert_not_called()
