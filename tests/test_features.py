from app.features import normalize_text, finglish_hint, link_risk, duplicate_fingerprint, custom_rule_match, image_needs_review


def test_normalize_persian_variants():
    assert normalize_text("سلام، كِی؟") == "سلام کی"


def test_finglish_hint_is_only_a_hint():
    assert finglish_hint("salam chetori")
    assert not finglish_hint("hello there")


def test_link_risk_flags_shorteners_without_claiming_reputation():
    assert "shortened_url" in link_risk("visit https://bit.ly/example")


def test_duplicate_fingerprint_detects_repeated_text():
    _, first = duplicate_fingerprint(-1001, "Join our group now")
    _, second = duplicate_fingerprint(-1001, "Join our group now")
    assert first is False
    assert second is True


def test_custom_rule_match():
    assert custom_rule_match("Please read the group rules", ["group rules"]) == "group rules"


def test_image_detection_only_flags_presence():
    assert image_needs_review({"photo": [{"file_id": "abc"}]})
    assert not image_needs_review({"text": "hello"})
