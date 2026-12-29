"""CSV user import (Story 69): preview (AB#205) and the import itself (AB#212).

Business logic only: no HTTP and no direct database access. The callers pass
in what comes from the data layer (existing national IDs, a create_user function).
Rules: docs/csv-import/CSV-contract.md. Duplicates and the end report reuse
Michal's modules (import_duplicates.py, import_report.py, AB#208/AB#214).
"""
import csv
import io
import re
from typing import Callable

from app.services.import_duplicates import find_duplicates, normalize_national_id
from app.services.import_report import (CREATED_WITH_PENDING_INVITATION, IMPORTED, REJECTED,
                                        SKIPPED, UNKNOWN, NOT_ATTEMPTED, build_report,
                                        duplicate_reason, outcome_for_create_result,
                                        report_to_csv)

REQUIRED_COLUMNS = ["national_id", "first_name", "last_name", "email", "role"]
# Approved by Yael on 02/12 (docs/auth-contract.md). admin exists but is never imported.
IMPORTABLE_ROLES = {"student", "lecturer", "teaching_assistant"}
MAX_ROWS = 1000
MAX_FILE_BYTES = 2 * 1024 * 1024
NAME_MAX_LEN = 50          # stricter than profiles (100), as agreed in the contract
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")

VALID, ERROR, DUPLICATE = "valid", "error", "duplicate"

# create_user(row) -> (status, reason); status is one of the contract answers:
# created / created_with_pending_invitation / email_exists / national_id_exists
# invalid / unknown / not_attempted
CreateUser = Callable[[dict], tuple[str, str]]


class CsvFileError(Exception):
    """The whole file is rejected (wrong encoding, missing column, too many rows...)."""


def is_valid_israeli_id(national_id: str) -> bool:
    """9 digits with a valid check digit (the Israeli ID algorithm)."""
    if not re.fullmatch(r"\d{9}", national_id):
        return False
    total = 0
    for i, ch in enumerate(national_id):
        n = int(ch) * (1 if i % 2 == 0 else 2)
        total += n if n < 10 else n - 9
    return total % 10 == 0


def _normalize(raw: dict) -> dict:
    return {
        "national_id": normalize_national_id(raw.get("national_id") or ""),
        "first_name": (raw.get("first_name") or "").strip(),
        "last_name": (raw.get("last_name") or "").strip(),
        "email": (raw.get("email") or "").strip().lower(),
        "role": (raw.get("role") or "").strip().lower(),
    }


def _row_errors(row: dict) -> list[str]:
    errors = []
    if not row["national_id"]:
        errors.append("חסרה תעודת זהות")
    elif not is_valid_israeli_id(row["national_id"]):
        errors.append("תעודת זהות לא תקינה")
    for field, label in (("first_name", "שם פרטי"), ("last_name", "שם משפחה")):
        if not row[field]:
            errors.append(f"חסר {label}")
        elif len(row[field]) > NAME_MAX_LEN:
            errors.append(f"{label} ארוך מ-{NAME_MAX_LEN} תווים")
    if not row["email"]:
        errors.append("חסר מייל")
    elif not EMAIL_RE.match(row["email"]):
        errors.append("מייל לא תקין")
    if not row["role"]:
        errors.append("חסר תפקיד")
    elif row["role"] == "admin":
        errors.append("אי אפשר ליצור מנהל מערכת בייבוא")
    elif row["role"] not in IMPORTABLE_ROLES:
        errors.append("תפקיד לא מוכר")
    return errors


def _read_rows(content: bytes) -> list[dict]:
    if not content.strip():
        raise CsvFileError("הקובץ ריק")
    if len(content) > MAX_FILE_BYTES:
        raise CsvFileError("הקובץ גדול מ-2MB")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvFileError("הקובץ לא בקידוד UTF-8. ב-Excel: שמירה בשם ← CSV UTF-8") from None
    reader = csv.DictReader(io.StringIO(text))
    headers = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED_COLUMNS if c not in headers]
    if missing:
        raise CsvFileError("חסרות עמודות חובה: " + ", ".join(missing))
    reader.fieldnames = headers
    rows = [r for r in reader if any((v or "").strip() for k, v in r.items() if k and isinstance(v, str))]
    if not rows:
        raise CsvFileError("אין בקובץ שורות נתונים")
    if len(rows) > MAX_ROWS:
        raise CsvFileError(f"בקובץ {len(rows)} שורות; המקסימום הוא {MAX_ROWS}")
    return rows


def national_ids_in_file(content: bytes) -> set[str]:
    """Valid national IDs in the file, so the caller can look up only these in the database."""
    ids = set()
    for raw in _read_rows(content):
        national_id = normalize_national_id(raw.get("national_id") or "")
        if is_valid_israeli_id(national_id):
            ids.add(national_id)
    return ids


def build_preview(content: bytes, existing_ids: set[str] | None = None) -> dict:
    """Validate the whole file and return every row with its status. Writes nothing.

    Order (decided with Michal, 16/12): validation first, then duplicates on every
    row whose ID is valid. An error wins: the row stays "error" and the duplicate
    reason is added to its list. Otherwise a duplicate row is "duplicate".
    """
    existing_ids = existing_ids or set()
    preview = []
    seen_emails: dict[str, int] = {}
    for index, raw in enumerate(_read_rows(content)):
        row_number = index + 2  # row 1 is the header, like in Excel
        row = _normalize(raw)
        errors = _row_errors(row)
        if row["email"] and row["email"] in seen_emails:
            errors.append(f"המייל כבר מופיע בשורה {seen_emails[row['email']]}")
        seen_emails.setdefault(row["email"], row_number)
        preview.append({"row_number": row_number, "data": row,
                        "status": ERROR if errors else VALID, "errors": errors})

    id_rows = [{"row_number": r["row_number"], "national_id": r["data"]["national_id"]}
               for r in preview if is_valid_israeli_id(r["data"]["national_id"])]
    valid_rows = {r["row_number"] for r in preview if r["status"] == VALID}
    duplicates = find_duplicates(id_rows, existing_ids, valid_rows)
    for r in preview:
        duplicate = duplicates.get(r["row_number"])
        if duplicate:
            r["errors"].append(duplicate_reason(duplicate))
            if r["status"] == VALID:
                r["status"] = DUPLICATE

    summary = {"total": len(preview)}
    for status in (VALID, ERROR, DUPLICATE):
        summary[status] = sum(1 for r in preview if r["status"] == status)
    return {"summary": summary, "rows": preview}


def run_import(content: bytes, existing_ids: set[str], create_user: CreateUser) -> dict:
    """AB#212: import only the valid rows and build the end report (contract section 4).

    The file is validated again here: the server never trusts a preview that
    the browser sends back. create_user is called once per valid row, and its
    answer is mapped with Michal's outcome_for_create_result().
    """
    preview = build_preview(content, existing_ids)
    outcomes = []
    interrupted = False
    for r in preview["rows"]:
        national_id = r["data"]["national_id"]
        invitation_pending = False
        if r["status"] == ERROR:
            outcome, reason = REJECTED, "; ".join(r["errors"])
        elif r["status"] == DUPLICATE:
            outcome, reason = SKIPPED, "; ".join(r["errors"])
        elif interrupted:
            outcome, reason = NOT_ATTEMPTED, "הייבוא נעצר בשורה קודמת"
        else:
            status, detail = create_user(dict(r["data"]))
            outcome, reason = outcome_for_create_result(status, detail)
            interrupted = outcome in (UNKNOWN, NOT_ATTEMPTED)
            invitation_pending = status == CREATED_WITH_PENDING_INVITATION
        result = {"row_number": r["row_number"], "national_id": national_id,
                  "outcome": outcome, "reason": reason}
        if invitation_pending:
            result["invitation_pending"] = True
        outcomes.append(result)
    report = build_report(outcomes)
    report["complete"] = not interrupted
    # Preserve every row, including committed successes, for reconciliation.
    report["results"] = outcomes
    report["csv"] = report_to_csv(report)
    return report


__all__ = ["CsvFileError", "build_preview", "run_import", "national_ids_in_file",
           "is_valid_israeli_id", "IMPORTED", "SKIPPED", "REJECTED"]
