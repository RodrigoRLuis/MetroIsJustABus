"""Container entry point: migrations must succeed before HTTP serving starts."""

import os

from platform_common.db import DatabaseConfig
from ticketing.app import create_app
from ticketing.migrate import migrate


def main():
    migrate(DatabaseConfig.from_environment("ticketing").url)
    create_app().run(host="0.0.0.0", port=int(os.getenv("PORT", "8001")))


if __name__ == "__main__":
    main()
