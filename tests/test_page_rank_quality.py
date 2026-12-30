from scripts.page_candidates import rank


def test_numeric_only_no_match():
    pages = {1: "12 25 100", 2: "question 12 and 25"}
    assert rank("12 25 100", pages) == []


def test_generic_exam_words_plus_numbers_no_match():
    pages = {
        1: "solve 3 and simplify 5",
        2: "simplify 3 solve 5",
    }
    assert rank("solve simplify 3 5", pages) == []


def test_generic_exam_words_do_not_dominate_topic():
    pages = {
        1: "solve simplify 5",
        2: "quadratic 5",
    }
    ranked = rank("solve simplify quadratic 5", pages)
    assert ranked and ranked[0][0] == 2


def test_positive_urdu_topic_and_signed_number():
    pages = {
        10: "مساوات −3 algebra",
        20: "solve 100",
    }
    ranked = rank("مساوات -3 algebra", pages)
    assert ranked and ranked[0][0] == 10 and ranked[0][1] > 0
