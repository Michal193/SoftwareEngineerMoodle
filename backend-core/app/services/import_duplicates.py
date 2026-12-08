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


def normalize_national_id(raw: str) -> str:
    """Remove spaces and restore leading zeros that Excel deletes (5-8 digits -> 9).

    Anything else is returned as is (only stripped), so the validation step
    can still reject it with a clear error.
    """
    value = (raw or "").strip().replace(" ", "")
    if value.isdigit() and 5 <= len(value) <= 8:
        return value.zfill(9)
    return value


def find_duplicates(rows: list[dict], existing_ids: set[str]) -> dict[int, Duplicate]:
    """Return {row_number: Duplicate} for every row that must be skipped.

    rows: [{"row_number": 2, "national_id": "908301666"}, ...] with IDs
          already normalized (normalize_national_id).
    existing_ids: national IDs that are already in the system.

    The FIRST time an ID appears in the file it is kept; later rows with the
    same ID are duplicates. If the ID already exists in the system, every row
    with it is skipped.
    """
    duplicates: dict[int, Duplicate] = {}
    first_seen: dict[str, int] = {}   # national_id -> first row number with it

    for row in rows:
        row_number, national_id = row["row_number"], row["national_id"]
        if national_id in existing_ids:
            duplicates[row_number] = Duplicate(row_number, national_id, EXISTS_IN_SYSTEM)
        elif national_id in first_seen:
            duplicates[row_number] = Duplicate(
                row_number, national_id, DUPLICATE_IN_FILE, first_row=first_seen[national_id])
        else:
            first_seen[national_id] = row_number
    return duplicates
