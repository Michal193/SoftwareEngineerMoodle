"""Tests for task #205 - CSV upload and read-only preview.
The fixture is synthetic data only (fake IDs, example.test emails)."""
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app
from app.services.user_import import build_preview, is_valid_israeli_id

client = TestClient(app)
SAMPLE = (Path(__file__).parent / "fixtures" / "sample_users_import.csv").read_bytes()
HEADER = "national_id,first_name,last_name,email,role\n"


def by_row(result):
    return {r["row_number"]: r for r in result["rows"]}


def test_israeli_id_check_digit():
    assert is_valid_israeli_id("000000018")
    assert not is_valid_israeli_id("000000019")
    assert not is_valid_israeli_id("12345")


def test_sample_file_statuses():
    rows = by_row(build_preview(SAMPLE))
    for n in (2, 3, 4, 5, 6, 14, 15):
        assert rows[n]["status"] == "valid", rows[n]
    assert "חסר שם פרטי" in rows[7]["errors"]
    assert "מייל לא תקין" in rows[8]["errors"]
    assert "תעודת זהות לא תקינה" in rows[9]["errors"]
    assert "אי אפשר ליצור מנהל מערכת בייבוא" in rows[10]["errors"]
    assert "המייל כבר מופיע בשורה 4" in rows[13]["errors"]


def test_normalization():
    rows = by_row(build_preview(SAMPLE))
    assert len(rows[14]["data"]["national_id"]) == 9          # leading zero restored
    assert rows[15]["data"]["email"] == "hana.weiss@example.test"
    assert rows[15]["data"]["role"] == "student"
    assert rows[15]["data"]["first_name"] == "חנה"


def test_summary_counts_match_rows():
    s = build_preview(SAMPLE)["summary"]
    assert s["total"] == 14 and s["valid"] + s["error"] + s["duplicate"] == 14


def test_endpoint_returns_preview():
    r = client.post("/api/core/users/import/preview",
                    files={"file": ("users.csv", SAMPLE, "text/csv")})
    assert r.status_code == 200
    assert r.json()["summary"]["total"] == 14


def test_missing_column_rejects_file():
    bad = "national_id,first_name,last_name,role\n000000018,a,b,student\n".encode()
    r = client.post("/api/core/users/import/preview", files={"file": ("u.csv", bad, "text/csv")})
    assert r.status_code == 400 and "email" in r.json()["detail"]


def test_non_utf8_rejects_file():
    bad = (HEADER + "000000018,נועה,כהן,a@b.test,student\n").encode("cp1255")
    r = client.post("/api/core/users/import/preview", files={"file": ("u.csv", bad, "text/csv")})
    assert r.status_code == 400 and "UTF-8" in r.json()["detail"]


def test_empty_and_too_many_rows():
    assert client.post("/api/core/users/import/preview",
                       files={"file": ("u.csv", HEADER.encode(), "text/csv")}).status_code == 400
    many = HEADER + "000000018,a,b,x@y.test,student\n" * 1001
    r = client.post("/api/core/users/import/preview", files={"file": ("u.csv", many.encode(), "text/csv")})
    assert r.status_code == 400 and "1000" in r.json()["detail"]
