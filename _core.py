"""Minimal shared helpers for the email-intelligence-pipeline scripts.

Replaces a previously private package with stdlib-only equivalents so the
pipeline is runnable as-is from a fresh clone.
"""
from __future__ import annotations

import logging
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

# Default DB location; override with EMAIL_INTELLIGENCE_DB.
DB_EMAIL_INTELLIGENCE = Path(
    os.environ.get(
        "EMAIL_INTELLIGENCE_DB",
        str(Path(__file__).resolve().parent / "data" / "email_intelligence.db"),
    )
)


def get_script_logger(name: str) -> logging.Logger:
    """Return a module-level logger with a sensible default handler."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
        logger.addHandler(handler)
        logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))
    return logger


@contextmanager
def get_db_connection(
    db_path: str | Path = DB_EMAIL_INTELLIGENCE,
) -> Generator[sqlite3.Connection, None, None]:
    """Sqlite connection context manager with auto commit/rollback + row factory."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def script_execution_context(
    script_name: str,
) -> Generator[logging.Logger, None, None]:
    """Wrap a script invocation with start/finish logging."""
    logger = get_script_logger(script_name)
    logger.info("script.start", extra={"script": script_name})
    try:
        yield logger
        logger.info("script.finish", extra={"script": script_name, "status": "ok"})
    except Exception:
        logger.exception("script.fail", extra={"script": script_name})
        raise
