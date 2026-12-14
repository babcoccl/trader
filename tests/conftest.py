"""Guard: refuse to run the suite against a working database.

The database tests drop and re-create every table, so a
``TEST_DATABASE_URL`` that names the paper account's database would
erase it. Every test database must end in ``_test`` (finding 6)."""

import os
import re

import pytest
from sqlalchemy.engine import make_url

from trader.core.config import get_settings


@pytest.fixture(autouse=True)
def _settings_cache_isolation():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def check_test_database_url(url: str | None) -> None:
    if not url:
        return
    name = make_url(url).database or ""
    if not name.endswith("_test"):
        raise ValueError(
            f"TEST_DATABASE_URL must name a database ending in _test; got '{name}'"
        )


def _worker_database_name(database: str, worker: str) -> str:
    stem = database[:-5] if database.endswith("_test") else database
    worker_database = f"{stem}_{worker}_test"
    if len(worker_database.encode()) > 63:
        raise ValueError(
            "pytest-xdist worker database name exceeds PostgreSQL's "
            f"63-byte limit: {worker_database!r}"
        )
    return worker_database


def _use_worker_database(config: pytest.Config) -> None:
    workerinput = getattr(config, "workerinput", None)
    raw_url = os.environ.get("TEST_DATABASE_URL")
    if not workerinput or not raw_url:
        return

    # Imported lazily so backtest unit tests run in environments without psycopg.
    from psycopg import connect, sql

    worker = workerinput["workerid"]
    if not re.fullmatch(r"[A-Za-z0-9]+", worker):
        raise ValueError(f"Unexpected pytest-xdist worker id: {worker!r}")
    url = make_url(raw_url)
    database = url.database or ""
    worker_database = _worker_database_name(database, worker)
    admin_url = url.set(drivername="postgresql").render_as_string(hide_password=False)
    with connect(admin_url, autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (worker_database,)
        ).fetchone()
        if not exists:
            conn.execute(
                sql.SQL("CREATE DATABASE {}").format(sql.Identifier(worker_database))
            )
    os.environ["TEST_DATABASE_URL"] = url.set(
        database=worker_database
    ).render_as_string(hide_password=False)


def pytest_configure(config: pytest.Config) -> None:
    try:
        _use_worker_database(config)
        check_test_database_url(os.environ.get("TEST_DATABASE_URL"))
    except ValueError as error:
        pytest.exit(str(error), returncode=2)
