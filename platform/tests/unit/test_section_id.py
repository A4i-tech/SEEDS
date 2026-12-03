from app.utils.section_id import section_id


def test_known_input_gives_fixed_id():
    assert section_id("schoolId", "board", "medium", 8, "B", "cls-1") == "sec_529e153441ee699c"


def test_missing_grade_uses_class_id_fallback():
    assert section_id("school-1", "CBSE", "EN", None, "A", "cls-1") == "sec_96a5476d0ccd4ae9"
