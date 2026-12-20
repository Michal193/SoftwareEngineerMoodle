"""Task #205 (US 69): read a users CSV and build a read-only preview.

Business logic only: nothing is written to the database here.
The rules follow the team contract "CSV-contract.md" (29/11/2026):
columns national_id, first_name, last_name, email, role - all required.
"""
import csv
import io
import re

REQUIRED_COLUMNS = ["national_id", "first_name", "last_name", "email", "role"]
# TODO: confirm the exact spelling with Yael (task #237) before release.
IMPORTABLE_ROLES = {"student", "lecturer", "teaching_assistant"}
MAX_ROWS = 1000
MAX_FILE_BYTES = 2 * 1024 * 1024
NAME_MAX_LEN = 50
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")


class CsvFileError(Exception):
    """The whole file is rejected (wrong encoding, missing column, too many rows...)."""


def is_valid_israeli_id(national_id: str) -> bool:
    """9 digits with a valid check digit (Luhn-style algorithm of the Israeli ID)."""
    if not re.fullmatch(r"\d{9}", national_id):
        return False
    total = 0
    for i, ch in enumerate(national_id):
        n = int(ch) * (1 if i % 2 == 0 else 2)
        total += n if n < 10 else n - 9
    return total % 10 == 0


def _normalize(raw: dict) -> dict:
    nid = (raw.get("national_id") or "").strip().replace(" ", "").replace("-", "")
    if nid.isdigit() and 5 <= len(nid) < 9:
        nid = nid.zfill(9)  # Excel drops leading zeros
    return {
        "national_id": nid,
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
        raise CsvFileError("הקובץ לא בקידוד UTF-8. ב-Excel: שמירה בשם ← CSV UTF-8")
    reader = csv.DictReader(io.StringIO(text))
    headers = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED_COLUMNS if c not in headers]
    if missing:
        raise CsvFileError("חסרות עמודות חובה: " + ", ".join(missing))
    reader.fieldnames = headers
    rows = [r for r in reader if any((v or "").strip() for k, v in r.items() if k)]
    if not rows:
        raise CsvFileError("אין בקובץ שורות נתונים")
    if len(rows) > MAX_ROWS:
        raise CsvFileError(f"בקובץ {len(rows)} שורות; המקסימום הוא {MAX_ROWS}")
    return rows


def build_preview(content: bytes) -> dict:
    """Validate the whole file and return every row with its status. Writes nothing."""
    preview = []
    seen_emails = {}
    for index, raw in enumerate(_read_rows(content)):
        row_number = index + 2  # row 1 is the header, like in Excel
        row = _normalize(raw)
        errors = _row_errors(row)
        if row["email"] and row["email"] in seen_emails:
            errors.append(f"המייל כבר מופיע בשורה {seen_emails[row['email']]}")
        seen_emails.setdefault(row["email"], row_number)
        preview.append({"row_number": row_number, "data": row,
                        "status": "error" if errors else "valid", "errors": errors})

    # TODO task #208 (Michal): mark national_id duplicates (inside the file and
    # in the database) with status "duplicate" here, before the summary is counted.

    summary = {"total": len(preview)}
    for status in ("valid", "error", "duplicate"):
        summary[status] = sum(1 for r in preview if r["status"] == status)
    return {"summary": summary, "rows": preview}
