"""End-of-import report for the CSV user import (Story 71, Task AB#214).

Contract section 4: a summary (imported / skipped as duplicate / rejected as
error) and a detailed list: row number in the file, national ID, reason.
The report can be downloaded as CSV.
"""
import csv
import io

from app.services.import_duplicates import DUPLICATE_IN_FILE, EXISTS_IN_SYSTEM, Duplicate

IMPORTED = "imported"
CREATED_WITH_PENDING_INVITATION = "created_with_pending_invitation"
UNKNOWN = "unknown"
NOT_ATTEMPTED = "not_attempted"
SKIPPED = "skipped"      # duplicate national ID (my part, AB#208)
REJECTED = "rejected"    # content error (validation, AB#205/AB#212)

OUTCOME_LABELS = {UNKNOWN: "נדרשת בדיקה – תוצאה לא ידועה",
                  NOT_ATTEMPTED: "לא בוצע", IMPORTED: "נקלט", SKIPPED: "דולג – כפילות", REJECTED: "נדחה – שגיאה"}


def duplicate_reason(duplicate: Duplicate) -> str:
    """Hebrew reason shown to the admin for a skipped row."""
    if duplicate.reason == DUPLICATE_IN_FILE:
        return f'ת"ז כפולה בתוך הקובץ (זהה לשורה {duplicate.first_row})'
    if duplicate.reason == EXISTS_IN_SYSTEM:
        return 'ת"ז כבר קיימת במערכת'
    raise ValueError(f"unknown duplicate reason: {duplicate.reason}")


def skipped_rows(duplicates: dict[int, Duplicate]) -> list[dict]:
    """Turn find_duplicates() output into report rows."""
    return [{"row_number": d.row_number, "national_id": d.national_id,
             "outcome": SKIPPED, "reason": duplicate_reason(d)}
            for d in duplicates.values()]


def outcome_for_create_result(status: str, reason: str = "") -> tuple[str, str]:
    """Map a create_user(...) answer (contract section 6) to (outcome, reason).

    national_id_exists can still happen at import time even after the preview
    (someone else created the user in between), so it is handled here too.
    """
    if status in (UNKNOWN, NOT_ATTEMPTED):
        return status, reason
    if status == CREATED_WITH_PENDING_INVITATION:
        return IMPORTED, reason
    if status == "created":
        return IMPORTED, ""
    if status == "national_id_exists":
        return SKIPPED, 'ת"ז כבר קיימת במערכת'
    if status == "email_exists":
        return REJECTED, "המייל כבר שייך למשתמש אחר"
    if status == "invalid":
        return REJECTED, reason or "נתונים לא תקינים"
    raise ValueError(f"unknown create_user status: {status}")


def build_report(row_outcomes: list[dict]) -> dict:
    """row_outcomes: one dict per data row: row_number, national_id, outcome, reason.

    "rows" lists failures and imported rows with warnings, in file order.
    """
    summary = {IMPORTED: 0, SKIPPED: 0, REJECTED: 0}
    for row in row_outcomes:
        if row["outcome"] not in OUTCOME_LABELS:
            raise ValueError(f"unknown outcome: {row['outcome']}")
        summary[row["outcome"]] = summary.get(row["outcome"], 0) + 1
    summary["total"] = len(row_outcomes)

    problems = sorted((r for r in row_outcomes if r["outcome"] != IMPORTED or r.get("invitation_pending")),
                      key=lambda r: r["row_number"])
    return {"summary": summary, "rows": problems}


def report_to_csv(report: dict) -> str:
    """The detailed list as CSV text. Starts with a BOM so Excel shows Hebrew correctly."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["row_in_file", "national_id", "outcome", "reason"])
    for row in report["rows"]:
        writer.writerow([row["row_number"], row["national_id"],
                         OUTCOME_LABELS[row["outcome"]], row["reason"]])
    return "\ufeff" + out.getvalue()
