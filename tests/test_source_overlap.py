from scripts.source_overlap import score


def test_score_counts_distinct_meaningful_terms():
    page = "Photosynthesis converts sunlight into chemical energy in plants."
    q = "Explain how photosynthesis converts sunlight and sunlight into energy?"
    a = "Plants use photosynthesis for chemical energy."
    assert score(q, a, page) == (4, 4)


def test_score_ignores_numbers_short_and_generic_words():
    page = "123 4567 is an example of 999."
    assert score("What is 123 and 4567?", "An example 999.", page) == (0, 1)


def test_score_supports_urdu():
    page = "پاکستان کا دارالحکومت اسلام آباد ہے اور یہ خوبصورت شہر ہے۔"
    q = "پاکستان کا دارالحکومت کون سا شہر ہے؟"
    a = "اسلام آباد خوبصورت دارالحکومت ہے۔"
    assert score(q, a, page) == (3, 4)
