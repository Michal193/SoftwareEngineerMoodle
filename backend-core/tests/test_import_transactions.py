"""Import transaction boundaries: Auth commits independently from SQL."""
from contextlib import contextmanager
from copy import deepcopy
import csv
import io

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.api.account_guard import admin_identity
from app.api.profile_routes import Identity
from app.api.admin_routes import get_admin_store, get_provisioner_factory
from app.services.user_admin import AccountUnavailable

CSV = b"""national_id,first_name,last_name,email,role
000000018,One,Test,one@example.test,lecturer
000000026,Two,Test,two@example.test,lecturer
000000034,Three,Test,three@example.test,lecturer
"""

@pytest.mark.parametrize("failure", ["provision", "commit"])
def test_failure_keeps_previous_commits_and_reports_uncertainty(failure):
    roles, auth_accounts, calls = {}, set(), []

    class Store:
        def __init__(self):
            self.pending = deepcopy(roles)

        def existing_national_ids(self, ids):
            return set()

    @contextmanager
    def connect(actor_id=None):
        store = Store()
        try:
            yield store
            if failure == "commit" and "000000026" in store.pending:
                raise AccountUnavailable()
            roles.clear()
            roles.update(store.pending)
        except AccountUnavailable:
            # SQL rollback does not roll back the external Auth provider.
            raise

    class Provisioner:
        def __init__(self, store):
            self.store = store

        def create_user(self, row):
            national_id = row["national_id"]
            calls.append(national_id)
            auth_accounts.add(national_id)
            self.store.pending[national_id] = row["role"]
            if failure == "provision" and national_id == "000000026":
                raise AccountUnavailable()
            return "created", ""

    app.dependency_overrides.update({
        admin_identity: lambda: Identity(user_id="admin-1", token="test"),
        get_admin_store: lambda: connect,
        get_provisioner_factory: lambda: Provisioner,
    })
    try:
        response = TestClient(app).post("/api/core/admin/users/import",
            files={"file": ("users.csv", CSV, "text/csv")})
    finally:
        for dependency in (admin_identity, get_admin_store, get_provisioner_factory):
            app.dependency_overrides.pop(dependency, None)

    assert response.status_code == 200
    report = response.json()
    assert roles == {"000000018": "lecturer"}
    assert auth_accounts == {"000000018", "000000026"}
    assert calls == ["000000018", "000000026"]  # third row must not run
    assert report["complete"] is False
    assert report["summary"] == {
        "imported": 1, "skipped": 0, "rejected": 0,
        "unknown": 1, "not_attempted": 1, "total": 3,
    }
    assert [row["outcome"] for row in report["results"]] == [
        "imported", "unknown", "not_attempted",
    ]
    rows = list(csv.DictReader(io.StringIO(report["csv"].lstrip("﻿"))))
    assert [row["row_in_file"] for row in rows] == ["3", "4"]
    assert rows[0]["outcome"] == "נדרשת בדיקה – תוצאה לא ידועה"
    assert rows[1]["outcome"] == "לא בוצע"


def test_complete_report_has_no_uncertain_rows():
    from app.services.user_import import run_import
    report = run_import(CSV, set(), lambda row: ("created", ""))
    assert report["complete"] is True
    assert report["summary"]["imported"] == 3
    assert len(report["results"]) == 3
    assert report["rows"] == []
