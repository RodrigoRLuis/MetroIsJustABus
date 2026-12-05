import logging
import os
from typing import Any

from flask import Flask, g

from core.database import DependencyUnavailable
from core.trips.api import blueprint as trips_blueprint
from platform_common.runtime import error_response, install_runtime


def create_app(database_url: str | None = None) -> Flask:
    app = Flask(__name__)
    app.config["CORE_DATABASE_URL"] = database_url or os.getenv("CORE_DATABASE_URL")
    install_runtime(
        app,
        "core",
        os.getenv("APP_VERSION", "0.1.0"),
        os.getenv("GIT_COMMIT", "local"),
    )
    app.register_blueprint(trips_blueprint)

    @app.errorhandler(DependencyUnavailable)
    def dependency_unavailable(error: DependencyUnavailable) -> Any:
        # The URL is never logged: it carries the database password.
        logging.getLogger("core").warning(
            str(error),
            extra={"component": "core", "correlation_id": getattr(g, "correlation_id", "")},
        )
        return error_response("DEPENDENCY_UNAVAILABLE", str(error), 503)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
