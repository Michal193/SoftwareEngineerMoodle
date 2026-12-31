"""Remove student identifiers before any text is sent to the AI (task 142, US 83 NFR Security).

Only three things may reach the AI: the submission text, the assignment instructions and the
grading criteria. Call build_ai_review_input() and send its result, nothing else.

Limits: emails, phone numbers and 9-digit ID numbers are found by their format. A name can only be
removed if the caller passes it in student_identifiers (pass the Hebrew and the English spelling).
Nicknames and spelling mistakes are not detected. A name that is also a normal word is removed too.
"""
import re

EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# A user ID (UUID), with or without hyphens.
UUID_PATTERN = re.compile(r"[0-9a-f]{8}(-?)[0-9a-f]{4}\1[0-9a-f]{4}\1[0-9a-f]{4}\1[0-9a-f]{12}", re.IGNORECASE)
# Between digits people type a hyphen (several Unicode kinds), a dot or a space.
SEPARATOR = r"[-.\s‐-―]?"
PHONE_PATTERN = re.compile(
    rf"(?<!\d)(?:\+?972{SEPARATOR}|0)(?:5\d|7\d|[23489]){SEPARATOR}\d{{3}}{SEPARATOR}\d{{4}}(?!\d)"
)
# The digits after a decimal point (3.141592653) are not an ID number.
ID_PATTERN = re.compile(r"(?<!\d)(?<!\d\.)(?:\d{9}|\d{8}-\d)(?!\d)")
# Hebrew vowel marks (nikud) that may appear between the letters of a name.
NIKUD = r"[֑-ֽֿ-ׇ]*"
# Hebrew attaches short words to a name, for example "ורחל" (and Rachel) or "לכהן".
HEBREW_PREFIX = r"(?P<prefix>[ובלכמשה]{0,2})"


def _identifier_patterns(student_identifiers: list[str]) -> list[str]:
    """Regex patterns for the known identifiers of this student, longest first."""
    patterns = {}
    for identifier in student_identifiers:
        cleaned = (identifier or "").strip()
        digits = re.sub(r"[\s.-]", "", cleaned)
        if digits.isdecimal():
            # An ID or phone number: also match it with separators or without leading zeros.
            body = SEPARATOR.join(digits.lstrip("0"))
            if len(digits.lstrip("0")) >= 5:
                patterns[rf"(?<!\d)(?P<prefix>)0*{body}(?!\d)"] = len(digits)
            continue

        words = [word for word in re.split(r"[\s_\-־]+", cleaned) if word]
        # The full name, each word alone, and all the words written together ("DanaLevi").
        for part in [cleaned, *words, "".join(words)]:
            if len(part) < 2:
                continue
            prefix = HEBREW_PREFIX if re.match(r"[א-ת]", part) else r"(?P<prefix>)"
            body = NIKUD.join(re.escape(letter) for letter in part) + NIKUD
            # "_" counts as a separator, so that "Dana_Levi" is also found.
            patterns[rf"(?<![^\W_]){prefix}{body}(?![^\W_])"] = len(part)
    return sorted(patterns, key=patterns.get, reverse=True)


def anonymize(text: str, student_identifiers: list[str] | None = None) -> str:
    """Return the text with emails, phones, ID numbers and the given identifiers replaced."""
    # Emails first: removing a name first would break an address such as dana.levi@x.com.
    text = EMAIL_PATTERN.sub("[EMAIL]", text)
    # The student's UUID goes next, as one piece: its digits can look like a phone or ID number.
    for identifier in student_identifiers or []:
        uuid = (identifier or "").strip()
        if UUID_PATTERN.fullmatch(uuid):
            parts = uuid.replace("-", "")
            pattern = "-?".join([parts[:8], parts[8:12], parts[12:16], parts[16:20], parts[20:]])
            text = re.sub(pattern, "[STUDENT]", text, flags=re.IGNORECASE)
    text = PHONE_PATTERN.sub("[PHONE]", text)
    text = ID_PATTERN.sub("[ID]", text)

    # UUIDs were handled above; splitting one into words would remove unrelated short text.
    others = [i for i in student_identifiers or [] if not UUID_PATTERN.fullmatch((i or "").strip())]
    for pattern in _identifier_patterns(others):
        text = re.sub(pattern, r"\g<prefix>[STUDENT]", text, flags=re.IGNORECASE)

    return text


def build_ai_review_input(
    submission_text: str,
    instructions: str,
    criteria: str,
    student_identifiers: list[str],
) -> dict:
    """Build the only data that may be sent to the AI for a first review of a submission."""
    if not submission_text or not submission_text.strip():
        raise ValueError("Submission text is empty")

    return {
        "submission_text": anonymize(submission_text, student_identifiers),
        "instructions": anonymize(instructions or "", student_identifiers),
        "criteria": anonymize(criteria or "", student_identifiers),
    }
