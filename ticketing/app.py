import os

from flask import Flask

from platform_common.runtime import install_runtime
from ticketing.domain.ticket_types import DatabaseUnavailable
from ticketing.handlers.ticket_types import public_blueprint
from ticketing.repositories.ticket_types import TicketTypeRepository
from ticketing.services.ticket_types import TicketTypeService


def create_app(repository=None, clock=None) -> Flask:
    app = Flask(__name__)
    install_runtime(
        app,
        "ticketing",
        os.getenv("APP_VERSION", "0.1.0"),
        os.getenv("GIT_COMMIT", "local"),
    )

    def service():
        if "ticket_type_service" not in app.extensions:
            database_url = os.getenv("TICKETING_DATABASE_URL")
            if repository is None and not database_url:
                raise DatabaseUnavailable()
            app.extensions["ticket_type_service"] = TicketTypeService(
                repository if repository is not None else TicketTypeRepository(database_url), clock
            )
        return app.extensions["ticket_type_service"]

    app.register_blueprint(public_blueprint(service))
    # Admin composition waits for the Core-owned JWT profile; no test verifier
    # is registered by a production entry point.
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8001")))
