from contextlib import contextmanager

import psycopg
import pytest

from app.data.admin_repository import admin_connection
from app.services.admin_service import (
    AdminForbidden,
    AdminUnavailable,
)
from app.services.user_import import CsvFileError


@pytest.fixture
def mock_connection(monkeypatch):
    @contextmanager
    def connect(*args, **kwargs):
        yield object()

    monkeypatch.setenv("CORE_ADMIN_DATABASE_URL", "test")
    monkeypatch.setattr(psycopg, "connect", connect)


def test_csv_error_preserved(mock_connection):
    with pytest.raises(CsvFileError):
        with admin_connection():
            raise CsvFileError("Missing required column")


def test_forbidden_preserved(mock_connection):
    with pytest.raises(AdminForbidden):
        with admin_connection():
            raise AdminForbidden()


def test_database_error_hidden(mock_connection):
    with pytest.raises(AdminUnavailable):
        with admin_connection():
            raise psycopg.OperationalError("Sensitive details")
