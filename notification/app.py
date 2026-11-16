import os
from datetime import datetime
from typing import Any, Callable

from flask import Flask

from notification.api import create_api
from notification.domain import utc_now
from notification.repository import open_repository
from platform_common.runtime import install_runtime


def create_app(
    repository_factory: Callable[[], Any] = open_repository,
    clock: Callable[[], datetime] = utc_now,
) -> Flask:
    app = Flask(__name__)
    install_runtime(
        app,
        "notification",
        os.getenv("APP_VERSION", "0.1.0"),
        os.getenv("GIT_COMMIT", "local"),
    )
    app.register_blueprint(create_api(repository_factory, clock))
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8002")))
