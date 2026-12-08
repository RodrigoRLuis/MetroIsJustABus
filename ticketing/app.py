import os
from datetime import datetime, timezone

from flask import Flask

from platform_common.runtime import install_runtime
from ticketing.catalogue_api import catalogue
from ticketing.purchase_api import purchases
from ticketing.purchases import SimulatedPayment
from ticketing.ticket_api import tickets


def create_app() -> Flask:
    app = Flask(__name__)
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
    )
    app.register_blueprint(catalogue)
    app.register_blueprint(purchases)
    app.register_blueprint(tickets)
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8001")))
