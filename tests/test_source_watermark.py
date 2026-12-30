from scripts.source_watermark import missing_pages


def test_missing_pages():
    samples = {
        3: b"",
        1: b"  \n\t ",
        4: b"/Artifact <</Subtype /Watermark>> BDC q BT (WM) Tj ET Q EMC",
        2: b"/Artifact <</Subtype /Watermark>> BDC (WM) Tj EMC BT (Body) Tj ET",
        5: b"BT (Content) Tj ET",
        6: b"/Span <</MCID 0>> BDC BT (Body) Tj ET EMC",
        7: b"/Artifact <</Subtype /Watermark>> BDC (WM) Tj EMC /Span BDC (Body) Tj EMC",
    }
    assert missing_pages(samples) == [1, 3, 4]


def test_missing_pages_empty():
    assert missing_pages({}) == []
