"""Tests for AB#208: duplicate national IDs in the CSV import.
Uses Shira's shared fixtures (tests/fixtures), the single source of truth."""
import csv
from pathlib import Path

from app.services.import_duplicates import (
    DUPLICATE_IN_FILE, EXISTS_IN_SYSTEM, find_duplicates, normalize_national_id)

FIXTURES = Path(__file__).parent / "fixtures"


def read_csv(name):
    # utf-8-sig: the fixtures are saved by Excel and start with a BOM
    with open(FIXTURES / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def import_rows():
    # Data starts at row 2 of the file (row 1 is the header)
    return [{"row_number": i, "national_id": normalize_national_id(r["national_id"])}
            for i, r in enumerate(read_csv("sample_users_import.csv"), start=2)]


def existing_ids():
    # Mock of the system: the users from the seed file
    return {normalize_national_id(r["national_id"]) for r in read_csv("existing_users_seed.csv")}


# ---------- normalize_national_id ----------

def test_restores_leading_zero_deleted_by_excel():
    assert normalize_national_id("71147102") == "071147102"


def test_removes_spaces():
    assert normalize_national_id(" 908 301 666 ") == "908301666"


def test_leaves_invalid_values_for_validation():
    assert normalize_national_id("1234") == "1234"            # too short to fix
    assert normalize_national_id("12345678a") == "12345678a"  # not digits
    assert normalize_national_id("") == ""


# ---------- find_duplicates ----------

def test_second_occurrence_in_file_is_skipped_first_is_kept():
    rows = [{"row_number": 2, "national_id": "111111118"},
            {"row_number": 3, "national_id": "111111118"}]
    result = find_duplicates(rows, existing_ids=set())
    assert list(result) == [3]
    assert result[3].reason == DUPLICATE_IN_FILE and result[3].first_row == 2


def test_id_already_in_system_is_skipped():
    rows = [{"row_number": 2, "national_id": "757491188"}]
    result = find_duplicates(rows, existing_ids={"757491188"})
    assert result[2].reason == EXISTS_IN_SYSTEM


def test_existing_id_twice_in_file_skips_both_rows():
    rows = [{"row_number": 2, "national_id": "757491188"},
            {"row_number": 3, "national_id": "757491188"}]
    result = find_duplicates(rows, existing_ids={"757491188"})
    assert {r.reason for r in result.values()} == {EXISTS_IN_SYSTEM}
    assert sorted(result) == [2, 3]


def test_no_rows_no_duplicates():
    assert find_duplicates([], existing_ids={"757491188"}) == {}


def test_leading_zero_and_full_id_are_the_same_person():
    rows = [{"row_number": 2, "national_id": normalize_national_id("071147102")},
            {"row_number": 3, "national_id": normalize_national_id("71147102")}]
    assert find_duplicates(rows, existing_ids=set())[3].first_row == 2


# ---------- which row is kept when one row has an error (decided with Shira) ----------

def test_valid_row_is_kept_even_if_an_earlier_row_with_the_same_id_has_an_error():
    rows = [{"row_number": 3, "national_id": "131860918"},    # bad email -> rejected
            {"row_number": 11, "national_id": "131860918"}]   # valid
    result = find_duplicates(rows, existing_ids=set(), valid_rows={11})
    assert list(result) == [3]                     # row 11 is imported
    assert result[3].reason == DUPLICATE_IN_FILE and result[3].first_row == 11


def test_first_valid_row_wins_among_several():
    rows = [{"row_number": n, "national_id": "131860918"} for n in (2, 5, 9)]
    result = find_duplicates(rows, existing_ids=set(), valid_rows={5, 9})
    assert sorted(result) == [2, 9]
    assert result[2].first_row == 5 and result[9].first_row == 5


def test_if_every_row_has_an_error_the_first_row_is_the_original():
    rows = [{"row_number": 2, "national_id": "131860918"},
            {"row_number": 4, "national_id": "131860918"}]
    result = find_duplicates(rows, existing_ids=set(), valid_rows=set())
    assert list(result) == [4] and result[4].first_row == 2


def test_row_with_error_that_exists_in_system_is_still_reported_as_existing():
    rows = [{"row_number": 12, "national_id": "757491188"}]
    result = find_duplicates(rows, existing_ids={"757491188"}, valid_rows=set())
    assert result[12].reason == EXISTS_IN_SYSTEM   # caller adds it to the row's errors


# ---------- Shira's fixtures ----------

def test_fixture_skips_exactly_the_expected_rows():
    expected_skipped = {int(r["row_in_file"]) for r in read_csv("expected_results.csv")
                        if r["expected_outcome"].startswith("דולג")}
    result = find_duplicates(import_rows(), existing_ids())

    assert set(result) == expected_skipped == {11, 12}
    assert result[11].reason == DUPLICATE_IN_FILE and result[11].first_row == 3
    assert result[12].reason == EXISTS_IN_SYSTEM


def test_fixture_does_not_touch_other_rows():
    result = find_duplicates(import_rows(), existing_ids())
    # e.g. row 14 (8 digits, fixed to 9) and row 4 are new people, not duplicates
    assert 14 not in result and 4 not in result


# ---------- edge cases (AB#284, US 71) ----------

def test_unicode_digits_become_ascii():
    # Arabic-Indic and full-width digits are the same number as ASCII digits
    assert normalize_national_id("٩٠٨٣٠١٦٦٦") == "908301666"
    assert normalize_national_id("９０８３０１６６６") == "908301666"
    assert normalize_national_id("٨٣٠١٦٦٦") == "008301666"   # and the leading zero is restored


def test_same_person_written_with_arabic_and_ascii_digits_is_a_duplicate():
    rows = [{"row_number": 2, "national_id": normalize_national_id("908301666")},
            {"row_number": 3, "national_id": normalize_national_id("٩٠٨٣٠١٦٦٦")}]
    result = find_duplicates(rows, existing_ids=set())
    assert set(result) == {3} and result[3].first_row == 2


def test_digit_like_symbols_are_left_for_validation():
    # superscripts look like digits but are not numbers; validation must reject them
    assert normalize_national_id("²³⁴⁵⁶") == "²³⁴⁵⁶"
    assert normalize_national_id("908\t301666") == "908\t301666"   # a tab is not removed


def test_too_short_or_too_long_ids_are_not_padded():
    assert normalize_national_id("1234") == "1234"
    assert normalize_national_id("1234567890") == "1234567890"


def test_empty_or_missing_id_becomes_empty_string():
    assert normalize_national_id(None) == ""
    assert normalize_national_id("   ") == ""


def test_three_rows_with_one_id_all_point_to_the_kept_row():
    rows = [{"row_number": n, "national_id": "908301666"} for n in (5, 9, 14)]
    result = find_duplicates(rows, existing_ids=set())
    assert set(result) == {9, 14}
    assert result[9].first_row == 5 and result[14].first_row == 5


def test_existing_id_matches_a_row_that_lost_its_leading_zero():
    rows = [{"row_number": 2, "national_id": normalize_national_id("8301666")}]
    result = find_duplicates(rows, existing_ids={"008301666"})
    assert result[2].reason == EXISTS_IN_SYSTEM


def test_largest_allowed_file_is_handled_quickly():
    # contract limit: 1,000 rows. Here every row has the same ID.
    import time
    rows = [{"row_number": n, "national_id": "908301666"} for n in range(2, 1002)]
    start = time.perf_counter()
    result = find_duplicates(rows, existing_ids=set())
    assert time.perf_counter() - start < 1
    assert len(result) == 999 and 2 not in result
