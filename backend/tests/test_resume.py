import pytest
from pdf_helpers import blank_pdf, text_pdf

from app.resume import MAX_BYTES, ResumeError, read_resume, remove_personal_details

SKILLS = ["Python developer who built a retrieval chatbot with FastAPI and Postgres."] * 4


def test_text_is_extracted_and_details_removed():
    text = read_resume(text_pdf(["Asha Rao", "Date of Birth: 12/03/2001", *SKILLS]))
    assert "retrieval chatbot" in text
    assert "2001" not in text


@pytest.mark.parametrize(
    "line",
    [
        "DOB - 12/03/2001",
        "Age: 24",
        "Age - 24",
        "Gender: Female",
        "Sex : M",
        "Religion Hindu",
        "Marital Status : Single",
        "Father's Name: R. Kumar",
        "Mother’s Occupation: Teacher",
        "Male",
        "Unmarried",
        "24 years old",
    ],
)
def test_personal_lines_are_dropped(line):
    assert remove_personal_details(f"Skills\n{line}\nProjects") == "Skills\nProjects"


def test_only_the_personal_field_is_cut():
    line = "asha@example.com | DOB: 12/03/2001 | Bengaluru"
    cleaned = remove_personal_details(line)
    assert "asha@example.com" in cleaned and "Bengaluru" in cleaned
    assert "2001" not in cleaned


def test_value_on_the_next_line_is_dropped():
    assert remove_personal_details("Date of Birth:\n12/03/2001\nSkills") == "Skills"


@pytest.mark.parametrize(
    "line",
    [
        "Languages: English, Hindi",
        "Built a message queue for image storage",
        "Gender-based violence classifier",
        "Single sign-on for 3 years of logs",
        "Average: 8.4 CGPA",
    ],
)
def test_ordinary_lines_are_kept(line):
    assert remove_personal_details(line) == line


@pytest.mark.parametrize(
    "pdf, message",
    [
        (b"hello", "not a PDF"),
        (b"%PDF-1.4 broken", "could not be read"),
        (b"%PDF" + b"0" * MAX_BYTES, "larger than 5 MB"),
        (blank_pdf(), "Scanned"),
        (blank_pdf(password="x"), "password"),
    ],
)
def test_unusable_files_are_explained(pdf, message):
    with pytest.raises(ResumeError, match=message):
        read_resume(pdf)
