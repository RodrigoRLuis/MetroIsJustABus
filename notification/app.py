import logging
import os
from collections.abc import Callable
from typing import Any

from flask import Flask, g

from notification.notifications.api import blueprint as notifications_blueprint
from notification.subscriptions.api import blueprint as subscriptions_blueprint
from platform_common.db import DependencyUnavailable
from platform_common.runtime import error_response, install_runtime


def create_app(
    database_url: str | None = None,
    public_key: str | None = None,
    clock: Callable[[], float] | None = None,
) -> Flask:
    """Arguments override the environment; tests pass them instead of setting variables."""
    app = Flask(__name__)
    app.config["NOTIFICATION_DATABASE_URL"] = database_url or os.getenv(
        "NOTIFICATION_DATABASE_URL"
    )
    app.config["JWT_PUBLIC_KEY"] = public_key or os.getenv("JWT_PUBLIC_KEY")
    if clock is not None:
        app.config["CLOCK"] = clock
    install_runtime(
        app,
        "notification",
        os.getenv("APP_VERSION", "0.1.0"),
        os.getenv("GIT_COMMIT", "local"),
    )
    app.register_blueprint(subscriptions_blueprint)
    app.register_blueprint(notifications_blueprint)

    @app.errorhandler(DependencyUnavailable)
    def dependency_unavailable(error: DependencyUnavailable) -> Any:
        # The URL is never logged: it carries the database password.
        logging.getLogger("notification").warning(
            str(error),
            extra={
                "component": "notification",
                "correlation_id": getattr(g, "correlation_id", ""),
            },
        )
        return error_response("DEPENDENCY_UNAVAILABLE", str(error), 503)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8002")))
