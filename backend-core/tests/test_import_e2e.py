"""AB#284: one end-to-end check of the CSV import through the real API.

The shared fixture file goes through the same two calls the admin screen makes:
  1. POST /admin/users/import/preview  -> what the admin sees before importing
  2. POST /admin/users/import          -> the import itself and its report
Every row is compared with tests/fixtures/expected_results.csv (the table the whole
team agreed on), and the preview must agree with the import row by row, so the admin
is never shown one thing and then gets another.

Fakes only: the database and Supabase Auth are replaced, so nothing real is created.
"""
import csv
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.account_guard import get_account_repository
from app.api.admin_routes import get_admin_store, get_provisioner_factory
from app.api.profile_routes import get_identity_repository
from app.main import app

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = (FIXTURES / "sample_users_import.csv").read_bytes()
AUTH = {"Authorization": "Bearer test-only-token"}

# expected_results.csv says it in Hebrew; the API answers with these words.
REPORT_OUTCOME = {"נקלט": "imported", "דולג – כפילות": "skipped", "נדחה – שגיאת תוכן": "rejected"}
PREVIEW_STATUS = {"imported": "valid", "skipped": "duplicate", "rejected": "error"}


def expected_rows():
    """{row number: report outcome} from the shared table, and the IDs that must be created."""
    with open(FIXTURES / "expected_results.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    outcomes = {int(r["row_in_file"]): REPORT_OUTCOME[r["expected_outcome"]] for r in rows}
    # Excel can drop a leading zero (row 14: 71147102); the import must create it as 9 digits.
    created = sorted(r["national_id"].zfill(9) for r in rows if r["expected_outcome"] == "נקלט")
    return outcomes, created


def seed_ids():
    """National IDs that are already in the system (existing_users_seed.csv)."""
    with open(FIXTURES / "existing_users_seed.csv", encoding="utf-8-sig", newline="") as f:
        return {r["national_id"].zfill(9) for r in csv.DictReader(f)}


@pytest.fixture
def api():
    created, actors = [], []
    seed = seed_ids()

    class Store:
        def existing_national_ids(self, ids):
            return seed & ids

    @contextmanager
    def connect(actor_id=None):
        actors.append(actor_id)
        yield Store()

    class Provisioner:
        def __init__(self, store):
            pass

        def create_user(self, row):
            created.append(row["national_id"])
            return "created", ""

    class Identity:
        def current_user(self, token):
            return {"id": "admin-1"}

    class Accounts:
        def own_account(self, token, user_id):
            return {"role": "admin", "status": "active"}

    overrides = {get_identity_repository: Identity, get_account_repository: Accounts,
                 get_admin_store: lambda: connect, get_provisioner_factory: lambda: Provisioner}
    app.dependency_overrides.update(overrides)
    yield TestClient(app), created, actors
    for dep in overrides:
        app.dependency_overrides.pop(dep, None)


def post(client, path):
    return client.post(path, headers=AUTH, files={"file": ("users.csv", SAMPLE, "text/csv")})


def test_full_import_through_the_api_matches_the_shared_expected_results(api):
    client, created, actors = api
    outcomes, expected_created = expected_rows()

    preview = post(client, "/api/core/admin/users/import/preview")
    assert preview.status_code == 200
    preview_status = {r["row_number"]: r["status"] for r in preview.json()["rows"]}
    assert created == []  # the preview writes nothing

    report = post(client, "/api/core/admin/users/import")
    assert report.status_code == 200
    body = report.json()

    # The numbers the admin sees: 7 imported, 2 skipped, 5 rejected.
    assert body["summary"] == {"imported": 7, "skipped": 2, "rejected": 5, "total": 14}
    assert body["complete"] is True

    # Every row, by its number in the file, ended as the shared table says.
    assert {r["row_number"]: r["outcome"] for r in body["results"]} == outcomes

    # The preview promised exactly what the import then did, row by row.
    assert preview_status == {n: PREVIEW_STATUS[o] for n, o in outcomes.items()}

    # Only the 7 valid people were created, each once, with a 9-digit ID.
    assert sorted(created) == expected_created

    # Every skipped or rejected row has a reason the admin can read.
    assert all(r["reason"] for r in body["results"] if r["outcome"] != "imported")

    # Each user is created in its own connection, recorded with the admin as the actor.
    assert actors.count("admin-1") == 7
