"""The test-database guard accepts only names ending in ``_test``."""

import pytest

from tests.conftest import _worker_database_name, check_test_database_url


def test_accepts_test_database() -> None:
    check_test_database_url(
        "postgresql+psycopg://trader:trader@localhost:5432/trader_test"
    )


def test_accepts_missing_url() -> None:
    check_test_database_url(None)
    check_test_database_url("")


def test_rejects_working_database() -> None:
    with pytest.raises(ValueError, match="got 'trader'"):
        check_test_database_url(
            "postgresql+psycopg://trader:trader@localhost:5432/trader"
        )


def test_rejects_service_database() -> None:
    with pytest.raises(ValueError, match="got 'postgres'"):
        check_test_database_url(
            "postgresql+psycopg://trader:trader@localhost:5432/postgres"
        )


def test_worker_database_name_keeps_test_suffix() -> None:
    assert _worker_database_name("trader_test", "gw0") == "trader_gw0_test"


def test_worker_database_name_rejects_postgres_truncation() -> None:
    with pytest.raises(ValueError, match="63-byte limit"):
        _worker_database_name("a" * 58 + "_test", "gw0")
