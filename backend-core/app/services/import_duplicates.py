"""Duplicate national IDs in the CSV user import (Story 71, Task AB#208).

Rule from docs/csv-import/CSV-contract.md, section 2:
a national ID that already exists in the system, or that appears twice in the
same file, is SKIPPED (never overwrites an existing user) and reported.
The rest of the file keeps going.

This module is pure logic: no HTTP and no database access.
- Shira's preview (AB#205) and import (AB#212) call find_duplicates().
- existing_ids must come from a trusted server-side lookup of public.profiles.
  That lookup does not exist yet (profiles RLS lets a user read only her own
  row), so until it does, callers and tests pass a mock set of IDs.
"""
from dataclasses import dataclass

DUPLICATE_IN_FILE = "duplicate_in_file"
EXISTS_IN_SYSTEM = "exists_in_system"


@dataclass(frozen=True)
class Duplicate:
    row_number: int            # row number in the file (the header is row 1)
    national_id: str
    reason: str                # DUPLICATE_IN_FILE or EXISTS_IN_SYSTEM
    first_row: int | None = None   # for DUPLICATE_IN_FILE: the row we kept


def _ascii_digits(value: str) -> str:
    """Turn any Unicode digit into its ASCII form (e.g. Arabic-Indic or full-width digits).

    Without this, "٩٠٨٣٠١٦٦٦" and "908301666" would count as two different people,
    and a non-ASCII ID could pass Python's \\d checks but fail the database rule [0-9]{9}.
    """
    return "".join(str(int(ch)) if ch.isdecimal() and not ch.isascii() else ch for ch in value)


def normalize_national_id(raw: str) -> str:
    """Remove spaces, turn Unicode digits into ASCII, and restore leading zeros
    that Excel deletes (5-8 digits -> 9).

    Anything else is returned as is (only stripped), so the validation step
    can still reject it with a clear error.
    """
    value = _ascii_digits((raw or "").strip().replace(" ", ""))
    if value.isascii() and value.isdigit() and 5 <= len(value) <= 8:
        return value.zfill(9)
    return value


def find_duplicates(rows: list[dict], existing_ids: set[str],
                    valid_rows: set[int] | None = None) -> dict[int, Duplicate]:
    """Return {row_number: Duplicate} for every row that must be skipped.

    rows: [{"row_number": 2, "national_id": "908301666"}, ...] with IDs
          already normalized (normalize_national_id). Rows whose ID itself is
          invalid should not be passed (there is nothing to compare).
    existing_ids: national IDs that are already in the system.
    valid_rows: row numbers that passed validation (Shira's check, AB#205).
          None means all rows are valid.

    Which row is kept when an ID appears more than once in the file
    (decided with Shira, CSV-contract.md):
      the first VALID row with that ID is kept, so an error in another row
      never blocks a person who has a correct row. Only if every row with that
      ID has an error, the first row in the file counts as the original.
    If the ID already exists in the system, every row with it is a duplicate.
    A row with an error that is also a duplicate stays "rejected"; the caller
    adds the duplicate reason to its list of problems.
    """
    if valid_rows is None:
        valid_rows = {row["row_number"] for row in rows}

    # The row we keep for each ID: the first valid one, else the first one
    kept: dict[str, int] = {}
    for row in rows:
        national_id, row_number = row["national_id"], row["row_number"]
        if row_number in valid_rows and (
                national_id not in kept or kept[national_id] not in valid_rows):
            kept[national_id] = row_number
        kept.setdefault(national_id, row_number)

    duplicates: dict[int, Duplicate] = {}
    for row in rows:
        row_number, national_id = row["row_number"], row["national_id"]
        if national_id in existing_ids:
            duplicates[row_number] = Duplicate(row_number, national_id, EXISTS_IN_SYSTEM)
        elif kept[national_id] != row_number:
            duplicates[row_number] = Duplicate(
                row_number, national_id, DUPLICATE_IN_FILE, first_row=kept[national_id])
    return duplicates
