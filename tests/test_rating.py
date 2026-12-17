from fsrs import Rating

from langtutor.engine.rating import Attempt, infer_rating, pron_close_to_native


def test_basic_ratings():
    assert infer_rating(Attempt(correct=False)) == Rating.Again
    assert infer_rating(Attempt(correct=True, answer_revealed=True)) == Rating.Again
    assert infer_rating(Attempt(correct=True, tries=2)) == Rating.Hard
    assert infer_rating(Attempt(correct=True, hint_used=True)) == Rating.Hard
    assert infer_rating(Attempt(correct=True)) == Rating.Good


def test_easy_needs_speed_enabled_fast_and_good_pronunciation():
    fast = Attempt(correct=True, latency_ms=900, pron_close=True)
    assert infer_rating(fast, median_latency_ms=1500, speed_enabled=False) == Rating.Good
    assert infer_rating(fast, median_latency_ms=1500, speed_enabled=True) == Rating.Easy
    assert infer_rating(fast, median_latency_ms=800, speed_enabled=True) == Rating.Good
    no_pron = Attempt(correct=True, latency_ms=900, pron_close=None)
    assert infer_rating(no_pron, median_latency_ms=1500, speed_enabled=True) == Rating.Good
    typed = Attempt(correct=True, latency_ms=900, spoken=False)
    assert infer_rating(typed, median_latency_ms=1500, speed_enabled=True) == Rating.Easy


def test_pron_compared_with_native_reference():
    # Real numbers: "Hola" scores ~70 even for the native TTS voice.
    assert pron_close_to_native(86, 90)
    assert not pron_close_to_native(78, 90)
    assert not pron_close_to_native(90, 90, [[100, 35]], [[100, 97]])  # one sound far worse
    assert pron_close_to_native(90, 90, [[100, 35]], [[100, 33]])  # native also low there (e.g. "chamo")
