"""Container entrypoint: python -m app.serve

Uvicorn on $PORT with our logging (log_config=None) and no access log: Cloud
Run already logs every request.
"""

import os

import uvicorn

from .logging_setup import setup_logging


def main() -> None:
    setup_logging()
    # One image, two services: the public API, or the private worker (ROLE=worker).
    target = "app.worker:app" if os.environ.get("ROLE") == "worker" else "app.main:app"
    uvicorn.run(
        target,
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8080")),
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    main()
