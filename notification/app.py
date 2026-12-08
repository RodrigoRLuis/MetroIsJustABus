import logging
import os
from typing import Any

from flask import Flask, g

from notification.notifications.api import blueprint as notifications_blueprint
from notification.subscriptions.api import blueprint as subscriptions_blueprint
from platform_common.auth import Clock, TokenVerifier, install_auth, load_public_key, utc_clock
from platform_common.db import DependencyUnavailable
from platform_common.runtime import error_response, install_runtime


def create_app(
    database_url: str | None = None,
    public_key: str | None = None,
    clock: Clock | None = None,
) -> Flask:
    """Arguments override the environment; tests pass them instead of setting variables.

    The public key is checked here, as core checks its own (ADR-005): a missing or placeholder
    JWT_PUBLIC_KEY stops notification at startup instead of failing every request with a token.
    """
    app = Flask(__name__)
    app.config["NOTIFICATION_DATABASE_URL"] = database_url or os.getenv(
        "NOTIFICATION_DATABASE_URL"
    )
    install_runtime(
        app,
        "notification",
        os.getenv("APP_VERSION", "0.1.0"),
        os.getenv("GIT_COMMIT", "local"),
    )
    key = load_public_key("JWT_PUBLIC_KEY", public_key or os.getenv("JWT_PUBLIC_KEY"))
    install_auth(app, TokenVerifier(key, clock or utc_clock))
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
