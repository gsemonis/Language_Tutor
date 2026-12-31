from datetime import timedelta

from fsrs import Rating

from langtutor.engine.rating import Attempt
from langtutor.engine.scheduler import ReviewScheduler
from langtutor.engine.store import Store, now_utc


def make():
    return ReviewScheduler(Store(":memory:"), fuzz=False)


def test_introduce_creates_recognize_and_produce():
    s = make()
    assert s.introduce("hola") == ["recognize", "produce"]
    assert s.introduce("hola") == []  # idempotent
    assert {d.facet for d in s.due()} == {"recognize", "produce"}


def test_unlock_chain_produce_write_read():
    s = make()
    s.introduce("hola")
    t = now_utc()
    assert s.review("hola", "produce", Attempt(correct=False), at=t).unlocked is None
    assert s.review("hola", "produce", Attempt(correct=True), at=t).unlocked == "write"
    assert s.review("hola", "write", Attempt(correct=True, spoken=False), at=t).unlocked == "read"
    assert s.store.get_card("hola", "read") is not None


def test_failed_card_comes_back_within_the_session():
    s = make()
    s.introduce("hola")
    t = now_utc()
    out = s.review("hola", "recognize", Attempt(correct=False), at=t)
    assert out.rating == Rating.Again
    assert out.due - t <= timedelta(minutes=10)


def test_correct_card_goes_away_for_longer():
    s = make()
    s.introduce("hola")
    t = now_utc()
    s.review("hola", "recognize", Attempt(correct=True), at=t)
    out = s.review("hola", "recognize", Attempt(correct=True), at=t + timedelta(minutes=10))
    assert out.due - t >= timedelta(days=1)


def test_due_orders_most_forgotten_first():
    s = make()
    t = now_utc() - timedelta(days=30)
    for item in ("a", "b"):
        s.introduce(item, at=t)
        s.review(item, "recognize", Attempt(correct=True), at=t)
        s.review(item, "recognize", Attempt(correct=True), at=t + timedelta(minutes=10))
    s.review("b", "recognize", Attempt(correct=True), at=t + timedelta(days=5))
    due = [d for d in s.due() if d.facet == "recognize"]
    assert [d.item_id for d in due][0] == "a"


def test_review_is_logged():
    s = make()
    s.introduce("hola")
    s.review("hola", "produce", Attempt(correct=True, latency_ms=1200), expected="hola", response="ola", verdict="correct")
    row = s.store.db.execute("SELECT * FROM review_log").fetchone()
    assert row["rating"] == int(Rating.Good) and row["latency_ms"] == 1200 and row["response"] == "ola"


def test_fast_means_the_learners_fastest_quarter():
    store = Store(":memory:")
    for i, ms in enumerate([1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000]):
        store.db.execute("INSERT INTO review_log (item_id, facet, at, rating, latency_ms) VALUES (?, 'produce', ?, 3, ?)",
                         (f"x{i}", f"2026-12-31T10:0{i}:00+00:00", ms))
    assert store.latency_quantile_ms("produce", 0.25) == 3000  # 2 of 8 are faster
    assert store.latency_quantile_ms("write", 0.25) is None
