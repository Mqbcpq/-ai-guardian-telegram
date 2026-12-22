from app.features import normalize_text, finglish_hint, link_risk, extract_urls, duplicate_fingerprint, custom_rule_match, image_needs_review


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


def test_process_local_caches_are_bounded():
    import app.features as features

    old_limit = features._MAX_CACHE_KEYS
    try:
        features._MAX_CACHE_KEYS = 3
        features._recent_text.clear()
        for user_id in range(10):
            features.remember_context(-1002, user_id, "hello")
        assert len(features._recent_text) <= 3

        features._recent_fingerprints.clear()
        for chat_id in range(10):
            features.duplicate_fingerprint(chat_id, "same text")
        assert len(features._recent_fingerprints) <= 3

        features._recent_activity.clear()
        for user_id in range(10):
            features.behavior_burst(-1002, user_id, limit=2, window=10)
        assert len(features._recent_activity) <= 3
    finally:
        features._MAX_CACHE_KEYS = old_limit
        features._recent_text.clear()
        features._recent_fingerprints.clear()
        features._recent_activity.clear()


def test_extract_urls_stops_at_whitespace_and_keeps_multiple_links():
    text = "Visit https://example.com/path and www.example.org now"
    assert extract_urls(text) == ["https://example.com/path", "www.example.org"]
