"""Tests for AB#205 (preview) and AB#212 (import) - CSV user import.
The fixtures are synthetic data only (fake IDs, example.test emails)."""
import csv
from pathlib import Path

import pytest

from app.services.user_import import (CsvFileError, build_preview, is_valid_israeli_id,
                                      national_ids_in_file, run_import)

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = (FIXTURES / "sample_users_import.csv").read_bytes()
HEADER = "national_id,first_name,last_name,email,role\n"


def _seed_ids():
    with open(FIXTURES / "existing_users_seed.csv", encoding="utf-8-sig") as f:
        return {row["national_id"] for row in csv.DictReader(f)}


def _expected():
    """{row_number: 'imported' | 'skipped' | 'rejected'} from expected_results.csv."""
    labels = {"נקלט": "imported", "דולג": "skipped", "נדחה": "rejected"}
    with open(FIXTURES / "expected_results.csv", encoding="utf-8-sig") as f:
        return {int(r["row_in_file"]): labels[r["expected_outcome"].split()[0]]
                for r in csv.DictReader(f)}


def by_row(result):
    return {r["row_number"]: r for r in result["rows"]}


def test_israeli_id_check_digit():
    assert is_valid_israeli_id("000000018")
    assert not is_valid_israeli_id("000000019")
    assert not is_valid_israeli_id("12345")


def test_preview_matches_shared_expected_results():
    rows = by_row(build_preview(SAMPLE, _seed_ids()))
    to_status = {"imported": "valid", "skipped": "duplicate", "rejected": "error"}
    for row_number, outcome in _expected().items():
        assert rows[row_number]["status"] == to_status[outcome], rows[row_number]


def test_preview_summary_and_reasons():
    result = build_preview(SAMPLE, _seed_ids())
    assert result["summary"] == {"total": 14, "valid": 7, "error": 5, "duplicate": 2}
    rows = by_row(result)
    assert "חסר שם פרטי" in rows[7]["errors"]
    assert "מייל לא תקין" in rows[8]["errors"]
    assert "תעודת זהות לא תקינה" in rows[9]["errors"]
    assert "אי אפשר ליצור מנהל מערכת בייבוא" in rows[10]["errors"]
    assert rows[11]["errors"] == ['ת"ז כפולה בתוך הקובץ (זהה לשורה 3)']
    assert rows[12]["errors"] == ['ת"ז כבר קיימת במערכת']
    assert "המייל כבר מופיע בשורה 4" in rows[13]["errors"]


def test_preview_without_database_ids_still_finds_in_file_duplicates():
    rows = by_row(build_preview(SAMPLE))
    assert rows[11]["status"] == "duplicate"
    assert rows[12]["status"] == "valid"


def test_normalization():
    rows = by_row(build_preview(SAMPLE))
    assert rows[14]["data"]["national_id"] == "071147102"   # leading zero restored
    assert rows[15]["data"]["email"] == "hana.weiss@example.test"
    assert rows[15]["data"]["role"] == "student"
    assert rows[15]["data"]["first_name"] == "חנה"


def test_error_wins_over_duplicate_and_first_valid_row_is_kept():
    content = (HEADER + "000000018,,Cohen,a@example.test,student\n"
               "000000018,Noa,Cohen,b@example.test,student\n").encode()
    rows = by_row(build_preview(content))
    assert rows[2]["status"] == "error"
    assert any("כפולה" in e for e in rows[2]["errors"])
    assert rows[3]["status"] == "valid"


def test_national_ids_in_file_returns_only_valid_ids():
    assert "071147102" in national_ids_in_file(SAMPLE)
    assert "526018156" not in national_ids_in_file(SAMPLE)


@pytest.mark.parametrize("content, message", [
    (b"", "ריק"),
    (b"national_id,first_name\n1,a\n", "חסרות עמודות חובה"),
    (HEADER.encode(), "אין בקובץ שורות"),
    ("national_id,first_name,last_name,email,role\n1,א,ב,c@d.ef,student\n".encode("cp1255"), "UTF-8"),
    ((HEADER + "000000018,a,b,c@d.ef,student\n" * 1001).encode(), "המקסימום"),
])
def test_whole_file_errors(content, message):
    with pytest.raises(CsvFileError, match=message):
        build_preview(content)


def test_run_import_matches_expected_results_and_calls_create_only_for_valid_rows():
    created = []

    def create_user(row):
        created.append(row["national_id"])
        return "created", ""

    report = run_import(SAMPLE, _seed_ids(), create_user)
    assert report["summary"] == {"imported": 7, "skipped": 2, "rejected": 5, "total": 14}
    assert len(created) == 7 and "071147102" in created
    outcomes = {r["row_number"]: r["outcome"] for r in report["rows"]}
    expected = {n: o for n, o in _expected().items() if o != "imported"}
    assert outcomes == expected
    assert report["csv"].startswith("\ufeffrow_in_file,national_id,outcome,reason")


def test_run_import_reports_create_user_answers_per_row():
    answers = {"908301666": ("email_exists", ""), "131860918": ("national_id_exists", "")}
    report = run_import(SAMPLE, set(), lambda row: answers.get(row["national_id"], ("created", "")))
    rows = {r["row_number"]: r for r in report["rows"]}
    assert rows[2]["outcome"] == "rejected" and "המייל" in rows[2]["reason"]
    assert rows[3]["outcome"] == "skipped"
