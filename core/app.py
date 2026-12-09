import logging
import os
from typing import Any

from flask import Flask, g

from core.accounts.api import blueprint as accounts_blueprint
from core.accounts.tokens import SIGNING_KEY_VARIABLE, TokenIssuer, load_signing_key
from core.audit.api import blueprint as audit_blueprint
from core.database import DependencyUnavailable
from core.disruptions.api import blueprint as disruptions_blueprint
from core.network.api import blueprint as network_blueprint
from core.schedules.api import blueprint as schedules_blueprint
from core.trips.api import blueprint as trips_blueprint
from platform_common.auth import Clock, TokenVerifier, install_auth, utc_clock
from platform_common.runtime import error_response, install_runtime


def create_app(database_url: str | None = None, clock: Clock | None = None) -> Flask:
    """Build core; ConfigurationError when the signing key is missing or invalid (TD-009).

    `clock` returns the current UTC instant; tests inject a fixed one.
    """
    signing_key = load_signing_key(os.getenv(SIGNING_KEY_VARIABLE))
    clock = clock or utc_clock

    app = Flask(__name__)
    app.config["CORE_DATABASE_URL"] = database_url or os.getenv("CORE_DATABASE_URL")
    app.extensions["core.clock"] = clock
    app.extensions["core.token_issuer"] = TokenIssuer(signing_key)
    # Core checks its own tokens with the public half of its key, so the two cannot disagree.
    install_auth(app, TokenVerifier(signing_key.public_key(), clock))
    install_runtime(
        app,
        "core",
        os.getenv("APP_VERSION", "0.1.0"),
        os.getenv("GIT_COMMIT", "local"),
    )
    app.register_blueprint(trips_blueprint)
    app.register_blueprint(accounts_blueprint)
    app.register_blueprint(network_blueprint)
    app.register_blueprint(schedules_blueprint)
    app.register_blueprint(disruptions_blueprint)
    app.register_blueprint(audit_blueprint)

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
