"""Turns an uploaded resume PDF into the text the interviewer may see.

Plain code on purpose: this runs before the candidate has consented, so nothing is sent to an AI.
"""

import io
import re

from pypdf import PdfReader

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 10
MAX_CHARS = 15_000
MIN_CHARS = 200  # less real text than this means a scanned or empty PDF


class ResumeError(Exception):
    """The message is shown to HR as it is."""


# Personal details the interview must never use. A match removes the rest of that field.
_DETAILS = re.compile(
    r"""\b(?:
        date\s+of\s+birth | birth\s*date | d\.?\s?o\.?\s?b\b\.? |
        marital\s+status | religion\b |
        (?:father|mother|spouse|husband|wife)(?:['’]?s)?\s+(?:name|occupation)\b |
        (?:age|sex|gender|caste)(?=\s*:|\s+[-–—]\s|\s*$)
    )""",
    re.IGNORECASE | re.VERBOSE,
)
# A field that is nothing but the value, for example "Male" or "24 years old".
_BARE_VALUE = re.compile(
    r"\s*(?:male|female|married|unmarried|single|\d{2}\s*(?:years?|yrs?)\s+old)\s*\.?\s*",
    re.IGNORECASE,
)
_SEPARATOR = re.compile(r"([|•;\t])")


def remove_personal_details(text: str) -> str:
    kept_lines = []
    value_comes_next = False  # the label was on one line and its value is on the next
    for line in text.splitlines():
        if value_comes_next and line.strip():
            value_comes_next = False
            continue
        parts = _SEPARATOR.split(line)
        changed = False
        for i in range(0, len(parts), 2):  # odd positions hold the separators
            match = _DETAILS.search(parts[i])
            if match:
                value_comes_next = not parts[i][match.end() :].strip(" :-–—") and len(parts) == 1
                parts[i] = parts[i][: match.start()]
                changed = True
            elif _BARE_VALUE.fullmatch(parts[i]):
                parts[i] = ""
                changed = True
        cleaned = "".join(parts)
        if changed:
            cleaned = cleaned.strip(" |•;\t")
            if not cleaned:
                continue
        kept_lines.append(cleaned)
    return "\n".join(kept_lines)


def read_resume(pdf: bytes) -> str:
    if len(pdf) > MAX_BYTES:
        raise ResumeError("The file is larger than 5 MB.")
    if not pdf.startswith(b"%PDF"):
        raise ResumeError("That is not a PDF file.")
    try:
        reader = PdfReader(io.BytesIO(pdf))
        if reader.is_encrypted:
            raise ResumeError("The PDF is password protected. Upload an unlocked copy.")
        text = "\n".join(page.extract_text() for page in reader.pages[:MAX_PAGES])
    except ResumeError:
        raise
    except Exception as error:  # pypdf raises many kinds of error on damaged files
        raise ResumeError("The PDF could not be read. It may be damaged.") from error

    text = text.replace("\x00", "")  # Postgres cannot store this character
    if len("".join(text.split())) < MIN_CHARS:
        raise ResumeError(
            "No readable text found. Scanned resumes are not supported; "
            "upload a PDF exported from a word processor."
        )
    return remove_personal_details(text)[:MAX_CHARS].strip()
