"""Tests for AB#214: the end-of-import report."""
import csv
import io
from pathlib import Path

import pytest

from app.services.import_duplicates import Duplicate, DUPLICATE_IN_FILE, EXISTS_IN_SYSTEM
from app.services.import_report import (
    IMPORTED, REJECTED, SKIPPED, build_report, outcome_for_create_result,
    report_to_csv, skipped_rows)

FIXTURES = Path(__file__).parent / "fixtures"
OUTCOME_FROM_FIXTURE = {"נקלט": IMPORTED, "דולג": SKIPPED, "נדחה": REJECTED}


def fixture_outcomes():
    """expected_results.csv translated to report rows."""
    with open(FIXTURES / "expected_results.csv", encoding="utf-8-sig", newline="") as f:
        return [{"row_number": int(r["row_in_file"]), "national_id": r["national_id"],
                 "outcome": OUTCOME_FROM_FIXTURE[r["expected_outcome"].split()[0]],
                 "reason": r["case"]}
                for r in csv.DictReader(f)]


def test_summary_matches_contract_7_imported_2_skipped_5_rejected():
    summary = build_report(fixture_outcomes())["summary"]
    assert summary == {IMPORTED: 7, SKIPPED: 2, REJECTED: 5, "total": 14}


def test_detail_rows_are_only_problems_in_file_order():
    rows = build_report(fixture_outcomes())["rows"]
    assert [r["row_number"] for r in rows] == [7, 8, 9, 10, 11, 12, 13]
    assert all(r["outcome"] != IMPORTED for r in rows)


def test_skipped_rows_have_clear_hebrew_reasons():
    rows = skipped_rows({
        11: Duplicate(11, "131860918", DUPLICATE_IN_FILE, first_row=3),
        12: Duplicate(12, "757491188", EXISTS_IN_SYSTEM)})
    assert rows[0]["reason"] == 'ת"ז כפולה בתוך הקובץ (זהה לשורה 3)'
    assert rows[1]["reason"] == 'ת"ז כבר קיימת במערכת'
    assert {r["outcome"] for r in rows} == {SKIPPED}


@pytest.mark.parametrize("status, outcome", [
    ("created", IMPORTED), ("national_id_exists", SKIPPED),
    ("email_exists", REJECTED), ("invalid", REJECTED)])
def test_create_user_answers_map_to_report_outcomes(status, outcome):
    assert outcome_for_create_result(status)[0] == outcome


def test_unknown_create_user_answer_is_an_error_not_a_silent_import():
    with pytest.raises(ValueError):
        outcome_for_create_result("something_new")


def test_unknown_outcome_is_rejected():
    with pytest.raises(ValueError):
        build_report([{"row_number": 2, "national_id": "1", "outcome": "maybe", "reason": ""}])


def test_empty_import_gives_zero_report():
    assert build_report([])["summary"] == {IMPORTED: 0, SKIPPED: 0, REJECTED: 0, "total": 0}


def test_csv_download_keeps_hebrew_and_opens_in_excel():
    text = report_to_csv(build_report(fixture_outcomes()))
    assert text.startswith("\ufeff")                       # BOM for Excel
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    assert rows[0] == ["row_in_file", "national_id", "outcome", "reason"]
    assert len(rows) == 1 + 7                                # header + 7 problem rows
    assert ["11", "131860918", "דולג – כפילות"] == rows[5][:3]
