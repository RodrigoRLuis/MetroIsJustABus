import os
from datetime import datetime, timezone
from threading import Event, Thread

from flask import Flask

from platform_common.runtime import install_runtime
from ticketing.backfill import CoreBackfillClient
from ticketing.catalogue_api import catalogue
from ticketing.occupancy_api import occupancy
from ticketing.occupancy_worker import project_occupancy
from ticketing.purchase_api import purchases
from ticketing.purchases import SimulatedPayment
from ticketing.ticket_api import tickets
from ticketing.validation_api import staff_validation_history, validations


def create_app() -> Flask:
    app = Flask(__name__)
    core_url = os.getenv("CORE_INTERNAL_URL")
    backfill = CoreBackfillClient(core_url) if core_url else None
    install_runtime(
        app,
        "ticketing",
        os.getenv("APP_VERSION", "0.1.0"),
        os.getenv("GIT_COMMIT", "local"),
    )
    app.config.update(
        TICKETING_DATABASE_URL=os.getenv("TICKETING_DATABASE_URL"),
        JWT_PUBLIC_KEY=os.getenv("JWT_PUBLIC_KEY"),
        PAYMENT_SIMULATOR=SimulatedPayment(os.getenv("TICKETING_PAYMENT_MODE", "approve")),
        PURCHASE_CLOCK=lambda: datetime.now(timezone.utc),
        TICKET_CLOCK=lambda: datetime.now(timezone.utc),
        OCCUPANCY_BACKFILL=backfill,
        VALIDATION_BACKFILL=backfill,
        VALIDATION_CLOCK=lambda: datetime.now(timezone.utc),
    )
    app.register_blueprint(catalogue)
    app.register_blueprint(purchases)
    app.register_blueprint(tickets)
    app.register_blueprint(occupancy)
    app.register_blueprint(validations)
    app.register_blueprint(staff_validation_history)
    return app


app = create_app()

if __name__ == "__main__":
    stop_projection = Event()
    database_url = app.config["TICKETING_DATABASE_URL"]
    if database_url:
        Thread(
            target=project_occupancy,
            args=(database_url, stop_projection),
            name="occupancy-projection",
            daemon=True,
        ).start()
    try:
        app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8001")))
    finally:
        stop_projection.set()
