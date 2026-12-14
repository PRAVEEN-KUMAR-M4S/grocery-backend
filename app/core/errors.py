import logging
from contextlib import contextmanager

from fastapi import HTTPException, status

logger = logging.getLogger(__name__)


@contextmanager
def db_errors(action: str):
    """Turn an unexpected database failure into a 502 instead of an unhandled 500.

    The client gets a short message; the full error goes to the server log only.
    """
    try:
        yield
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Database call failed while trying to %s", action)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not {action}",
        ) from exc
