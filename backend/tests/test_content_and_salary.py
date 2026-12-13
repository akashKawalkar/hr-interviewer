import pytest

from app.content import Content, get_content
from app.salary import compare, level_for


def test_content_files_load_and_are_consistent():
    content = get_content()
    assert len(content.competencies) == 6
    assert set(content.questions) == {"fresher", "experienced"}
    assert all(set(c.anchors) == {1, 3, 5} for c in content.competencies)


def test_a_typo_in_a_competency_id_is_caught():
    data = get_content().model_dump()
    data["questions"]["fresher"][0]["competencies"] = ["comunication"]
    with pytest.raises(ValueError, match="unknown competencies"):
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
