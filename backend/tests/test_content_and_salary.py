import pytest

from app.content import Content, get_content
from app.salary import compare, level_for


def test_content_files_load_and_are_consistent():
    content = get_content()
    assert len(content.competencies) == 6
    assert set(content.questions) == {"fresher", "experienced"}
    subs = [s for c in content.competencies for s in c.subcriteria]
    assert all(len(s.checks) >= 2 for s in subs)


def test_a_typo_in_a_sub_criterion_id_is_caught():
    data = get_content().model_dump()
    data["questions"]["fresher"][0]["assesses"] = ["claritty"]
    with pytest.raises(ValueError, match="unknown sub-criteria"):
        Content.model_validate(data)


@pytest.mark.parametrize(
    "years, level",
    [(0, "fresher"), (0.5, "0-2"), (1.9, "0-2"), (2, "2-4"), (4, "4-6"), (6, "4-6")],
)
def test_levels(years, level):
    assert level_for(years) == level


@pytest.mark.parametrize("years", [-1, 6.5])
def test_experience_outside_the_role_is_rejected(years):
    with pytest.raises(ValueError):
        level_for(years)


@pytest.mark.parametrize(
    "expected, result",
    [(99, "below"), (100, "within"), (200, "within"), (201, "above")],
)
def test_band_limits(expected, result):
    assert compare(expected, 100, 200) == result
