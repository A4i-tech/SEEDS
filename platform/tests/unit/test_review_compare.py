from app.remediation.review_compare import compare_pages

RAW = "Water is a liquid at room temperature.\n\n1. Boil the water first.\n\n2. Add the rice slowly.\n"


def _p(text: str) -> dict:
    return {"type": "paragraph", "text": text}


def _kinds(raw: str, blocks: list[dict]) -> list[str]:
    return [f["type"] for f in compare_pages(raw, blocks, 3)]


def test_clean_page_has_no_flags():
    blocks = [_p("Water is a liquid at room temperature."), _p("1. Boil the water first."), _p("2. Add the rice slowly.")]
    assert compare_pages(RAW, blocks, 3) == []


def test_sequence_difference():
    blocks = [_p("1. Boil the water first."), _p("Water is a liquid at room temperature."), _p("2. Add the rice slowly.")]
    assert _kinds(RAW, blocks) == ["sequence_difference"]


def test_numbering_difference():
    blocks = [_p("Water is a liquid at room temperature."), _p("1. Boil the water first."), _p("3. Add the rice slowly.")]
    flags = compare_pages(RAW, blocks, 3)
    assert [f["type"] for f in flags] == ["numbering_difference"]
    assert flags[0]["page"] == 3 and flags[0]["needs_check"] is True


def test_list_items_have_no_numbering_flag():
    blocks = [_p("Water is a liquid at room temperature."), {"type": "list", "items": ["Boil the water first.", "Add the rice slowly."]}]
    assert _kinds(RAW, blocks) == []


def test_dropped_label_in_labelled_list_is_flagged():
    items = ["1. Boil the water first.", "Add the rice slowly."]
    blocks = [_p("Water is a liquid at room temperature."), {"type": "list", "items": items}]
    assert _kinds(RAW, blocks) == ["numbering_difference"]


def test_missing_content():
    blocks = [_p("Water is a liquid at room temperature."), _p("1. Boil the water first.")]
    flags = compare_pages(RAW, blocks, 3)
    assert [f["type"] for f in flags] == ["missing_content"]
    assert "rice" in flags[0]["text"]


def test_repeated_raw_line_keeps_order():
    raw = "Answer: first\n\nAnswer: first\n\nDone with it.\n"
    blocks = [_p("Answer: first"), _p("Answer: first"), _p("Done with it.")]
    assert compare_pages(raw, blocks, 3) == []


RICH_RAW = "Chapter heading\n\nApples are red\n\nBananas are yellow\n\nName Color\n\nApple Red\n\nBanana Yellow\n"


def _rich(items: list[str]) -> list[dict]:
    return [
        {"type": "heading", "text": "Chapter heading"},
        {"type": "list", "items": items},
        {"type": "table", "header": ["Name", "Color"], "rows": [["Apple", "Red"], ["Banana", "Yellow"]]},
    ]


def test_list_table_heading_clean():
    assert compare_pages(RICH_RAW, _rich(["Apples are red", "Bananas are yellow"]), 3) == []


def test_dropped_list_item_is_missing_content():
    assert _kinds(RICH_RAW, _rich(["Apples are red"])) == ["missing_content"]


def test_image_marker_line_is_skipped():
    raw = "Boil the water first.\n\n<image id='a'/>"
    assert compare_pages(raw, [_p("Boil the water first.")], 3) == []


def test_text_the_pipeline_removed_on_purpose_is_not_missing_content():
    raw = RAW + "\nPage no. 132\n"
    blocks = [_p("Water is a liquid at room temperature."), _p("1. Boil the water first."), _p("2. Add the rice slowly.")]

    assert [f["type"] for f in compare_pages(raw, blocks, 3)] == ["missing_content"]
    assert compare_pages(raw, blocks, 3, [{"kind": "page number", "value": "Page no. 132"}]) == []
