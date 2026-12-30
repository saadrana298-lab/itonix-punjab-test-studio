from scripts.page_integrity import group_repeats


def test_group_repeats_whitespace_case_and_blank():
    pages = {
        5: "  Hello   WORLD ",
        1: "hello world",
        3: "HELLO\nworld",
        2: "",
        4: "   \t\n ",
        6: " ",
        7: "unique",
        8: "pair",
        9: "PAIR",
    }
    assert group_repeats(pages) == [[1, 3, 5], [2, 4, 6]]


def test_group_repeats_empty_and_below_threshold():
    assert group_repeats({}) == []
    assert group_repeats({1: "a", 2: "a"}) == []
