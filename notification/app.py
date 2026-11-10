import os

from flask import Flask

from platform_common.runtime import install_runtime


def create_app() -> Flask:
    app = Flask(__name__)
    install_runtime(
        app,
        "notification",
        os.getenv("APP_VERSION", "0.1.0"),
        os.getenv("GIT_COMMIT", "local"),
    )
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8002")))
