"""Salary rules. Plain code on purpose: the AI never decides whether a figure is acceptable."""

from typing import Literal

Level = Literal["fresher", "0-2", "2-4", "4-6"]
Alignment = Literal["below", "within", "above"]


def level_for(experience_years: float) -> Level:
    """No full-time work is a fresher. A boundary year goes up: exactly 2 is '2-4'."""
    if not 0 <= experience_years <= 6:
        raise ValueError("experience must be between 0 and 6 years")
    if experience_years == 0:
        return "fresher"
    if experience_years < 2:
        return "0-2"
    if experience_years < 4:
        return "2-4"
    return "4-6"


def compare(expected_ctc: int, min_ctc: int, max_ctc: int) -> Alignment:
    """The band limits themselves count as within."""
    if expected_ctc < min_ctc:
        return "below"
    if expected_ctc > max_ctc:
        return "above"
    return "within"
