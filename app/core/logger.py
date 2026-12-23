import logging
import sys

# ==============================================================================
# Application Logging Factory
# ==============================================================================
# Default format keeps console and container logs easy to scan across FastAPI,
# Uvicorn, and service modules.
DEFAULT_LOG_FORMAT = "[%(levelname)s] %(name)s - %(message)s"


def get_logger(name: str) -> logging.Logger:
    """Return a configured, idempotent stdout logger for the given module name.

    What it does:
        Fetches (or creates) a named Python `logging.Logger`, attaches a single
        `StreamHandler` writing to `sys.stdout` only if no handlers exist yet,
        disables propagation to avoid duplicate lines under root/Uvicorn handlers,
        and sets the default level to `INFO`.

    Usage:
        At the top of a module:
            from app.core.logger import get_logger
            logger = get_logger(__name__)
            logger.info("Service started")

    Maintenance note for graduates:
        Do not call `logging.basicConfig()` inside request handlers. If you need
        JSON logs or log-level overrides via env vars (e.g. `LOG_LEVEL`), update
        this factory once rather than per-file.
    """
    logger = logging.getLogger(name)

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(DEFAULT_LOG_FORMAT))
        logger.addHandler(handler)

    # Prevent duplicate records if a parent/root logger also has handlers.
    logger.propagate = False
    logger.setLevel(logging.INFO)

    return logger