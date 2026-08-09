from one_piece_world.wiki_sync import make_record


def test_crew_box_factual_fields():
    record = make_record(
        123,
        "Example Pirates",
        "https://example.test/Example_Pirates",
        """{{Crew Box
|ename = Translated Name (citation)
|jroger = Example Pirates Flag.png
|first = [[Chapter 10]]; [[Episode 6]]
|extra1 = [[Example Captain]]
|extra1title = Admiral
|ship = [[Example Ship]]
}}""",
        continuity="canon",
        former=False,
    )
    assert record["official_name"] == "Example Pirates"
    assert record["captain_name"] == "Example Captain"
    assert record["ships"] == ["Example Ship"]
    assert record["manga_debut"] == "Chapter 10"
    assert record["anime_debut"] == "Episode 6"
    assert record["spoiler_level"] == "anime"
    assert record["jolly_roger_url"].endswith("Example%20Pirates%20Flag.png")
