from one_piece_world.services import (
    calculate_rating,
    influence_score,
    rating_tier,
    role_suggestions,
)


def test_rating_weights():
    assert calculate_rating(100, 100, 100, 100) == 100
    assert calculate_rating(100, 0, 0, 0) == 40


def test_rating_tiers():
    assert rating_tier(399) == "rookie" and rating_tier(850) == "emperor"


def test_country_influence_weights():
    assert influence_score(100, 100, 100, 100) == 100
    assert influence_score(100, 0, 0, 0) == 50


def test_senior_suggestions_require_contribution():
    assert role_suggestions(["organiser"], 10) == ["Navigator"]
    assert role_suggestions(["organiser"], 60) == ["Navigator / Officer"]
