"""Review scheduling with FSRS, on top of the store.

Each item has up to four cards (facets), each with its own FSRS schedule:
  recognize  hear Spanish -> meaning           created when the item is introduced
  produce    English -> say the Spanish        created when the item is introduced
  write      English -> type the Spanish       unlocked by the first successful produce
  read       Spanish text -> meaning           unlocked by the first successful write

A failed card comes due again within minutes (FSRS learning/relearning steps), so the
session can bring it back until it's recalled once (successive relearning).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta

from fsrs import Card, Rating, Scheduler

from langtutor.engine.rating import Attempt, infer_rating
from langtutor.engine.store import Store, iso, now_utc

FACETS = ("recognize", "produce", "write", "read")
INTRO_FACETS = ("recognize", "produce")
UNLOCKS = {"produce": "write", "write": "read"}  # success on key unlocks value
TARGET_RETENTION = 0.9
SPEED_EASY_AFTER = timedelta(days=14)  # speed-based Easy only after this much history
MIN_LATENCY_SAMPLES = 20
# Easy needs an answer faster than 3 of 4 of the learner's own: at the median, 38% of first-try
# spoken answers would be Easy, too many while recall is 70-80% (lesson 12 review, 2026-12-31).
FAST_QUANTILE = 0.25
PARAMS_SETTING = "fsrs_parameters"  # tuned FSRS parameters, a JSON list (tools/tune_fsrs.py)


@dataclass
class DueCard:
    item_id: str
    facet: str
    retrievability: float  # probability of recall now (lower = more urgent)


@dataclass
class ReviewOutcome:
    rating: Rating
    due: datetime
    unlocked: str | None  # facet newly unlocked by this review, if any
    log_id: int | None = None  # the review_log row written


class ReviewScheduler:
    def __init__(self, store: Store, desired_retention: float = TARGET_RETENTION, fuzz: bool = True) -> None:
        self.store = store
        # Parameters fitted to the learner's reviews (tools/tune_fsrs.py), else FSRS's defaults.
        tuned = store.get_setting(PARAMS_SETTING)
        params = {"parameters": json.loads(tuned)} if tuned else {}
        self.fsrs = Scheduler(**params, desired_retention=desired_retention, enable_fuzzing=fuzz)

    # --- introducing items --------------------------------------------------------
    def introduce(self, item_id: str, at: datetime | None = None) -> list[str]:
        """Create the starting cards for a new item. Returns the facets created."""
        created = []
        for facet in INTRO_FACETS:
            if self.store.get_card(item_id, facet) is None:
                self._create(item_id, facet, at)
                created.append(facet)
        return created

    def _create(self, item_id: str, facet: str, at: datetime | None) -> None:
        card = Card(due=at or now_utc())
        self.store.put_card(item_id, facet, card.to_dict(), card.due)

    # --- what's due ----------------------------------------------------------------
    def due(self, now: datetime | None = None, limit: int | None = None) -> list[DueCard]:
        """Due cards, most at risk of being forgotten first."""
        now = now or now_utc()
        out = []
        for sc in self.store.cards(due_before=now):
            card = Card.from_dict(sc.fsrs)
            out.append(DueCard(sc.item_id, sc.facet, self.fsrs.get_card_retrievability(card, now)))
        out.sort(key=lambda d: d.retrievability)
        return out[:limit] if limit else out

    # --- recording a review ----------------------------------------------------------
    def speed_enabled(self, now: datetime | None = None) -> bool:
        first = self.store.first_review_at()
        return first is not None and (now or now_utc()) - first >= SPEED_EASY_AFTER

    def review(
        self,
        item_id: str,
        facet: str,
        attempt: Attempt,
        *,
        at: datetime | None = None,
        session_id: int | None = None,
        **log_fields: object,
    ) -> ReviewOutcome:
        at = at or now_utc()
        stored = self.store.get_card(item_id, facet)
        if stored is None:
            raise KeyError(f"no {facet} card for {item_id!r}")

        fast = self.store.latency_quantile_ms(facet, FAST_QUANTILE)
        enough = fast is not None and self._latency_samples(facet) >= MIN_LATENCY_SAMPLES
        rating = infer_rating(attempt, fast if enough else None, self.speed_enabled(at))

        card, _ = self.fsrs.review_card(Card.from_dict(stored.fsrs), rating, at)
        self.store.put_card(item_id, facet, card.to_dict(), card.due)
        log_id = self.store.log_review(
            session_id=session_id,
            item_id=item_id,
            facet=facet,
            at=iso(at),
            rating=int(rating),
            tries=attempt.tries,
            hint_used=int(attempt.hint_used),
            latency_ms=attempt.latency_ms,
            response_kind="spoken" if attempt.spoken else "typed",
            **log_fields,
        )

        unlocked = None
        nxt = UNLOCKS.get(facet)
        if nxt and rating != Rating.Again and self.store.get_card(item_id, nxt) is None:
            self._create(item_id, nxt, at)
            unlocked = nxt
        return ReviewOutcome(rating, card.due, unlocked, log_id)

    def retrievability(self, item_id: str, facet: str, now: datetime | None = None) -> float | None:
        """Chance of recalling the card now (0-1), or None if there's no card."""
        stored = self.store.get_card(item_id, facet)
        if stored is None:
            return None
        return self.fsrs.get_card_retrievability(Card.from_dict(stored.fsrs), now or now_utc())

    def is_new(self, item_id: str, facet: str) -> bool:
        """True if the card exists but has never been reviewed."""
        stored = self.store.get_card(item_id, facet)
        return stored is not None and stored.fsrs.get("last_review") is None

    def _latency_samples(self, facet: str) -> int:
        row = self.store.db.execute(
            "SELECT COUNT(*) FROM review_log WHERE facet=? AND latency_ms IS NOT NULL", (facet,)
        ).fetchone()
        return int(row[0])
