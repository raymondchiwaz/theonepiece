from one_piece_world.services import role_suggestions


def test_role_suggestions_map_interests():
    assert role_suggestions(["organiser"], 10) == ["Navigator"]
    assert role_suggestions(["creative", "helpful"], 10) == ["Doctor", "Musician"]


def test_role_suggestions_senior_needs_contribution():
    assert role_suggestions(["competitive"], 49) == ["Combatant"]
    assert role_suggestions(["competitive"], 50) == ["Senior Combatant"]


def test_role_fallback_is_friendly():
    assert role_suggestions(["nothing-matches"], 0) == ["All-Rounder"]
