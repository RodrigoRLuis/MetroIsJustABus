import os
import signal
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
from ticketing.trip_event_worker import consume_trip_events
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
        OCCUPANCY_CLOCK=lambda: datetime.now(timezone.utc),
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
    stop_workers = Event()
    workers = []
    database_url = app.config["TICKETING_DATABASE_URL"]
    rabbitmq_url = os.getenv("RABBITMQ_URL")
    if database_url:
        workers.append(Thread(
            target=project_occupancy,
            args=(database_url, stop_workers),
            name="occupancy-projection",
            daemon=True,
        ))
        if rabbitmq_url:
            workers.append(Thread(
                target=consume_trip_events,
                args=(database_url, rabbitmq_url, stop_workers),
                name="trip-events",
                daemon=True,
            ))

    def terminate(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, terminate)
    try:
        for worker in workers:
            worker.start()
        app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8001")))
    finally:
        stop_workers.set()
        for worker in workers:
            if worker.ident is not None:
                worker.join(timeout=3)
