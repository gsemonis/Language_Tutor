"""Tune the review schedule to the learner's own data (run at a review lesson).

1. Find misses that were the speech recognizer's, not the learner's: a spoken Again whose
   transcript today's answer checker accepts ("S. D." for es de), or whose recording, scored
   now, passes the same pronunciation rescue a lesson uses, unless the transcript is another
   word the learner knows ("esta es" for este es). Recordings are found by transcribing the
   session's step files and matching the logged text.
2. Mark those reviews `misheard` with rating Good (the original is kept in a backup).
3. Fit FSRS parameters to all reviews (py-fsrs Optimizer; needs torch) and store them in the
   settings table (`fsrs_parameters`), where the scheduler picks them up.
4. Rebuild every card by replaying its reviews with those parameters.

    python tools/tune_fsrs.py            # show what would change
    python tools/tune_fsrs.py --apply    # back up the database first

Needs the Azure key (.env) for scoring and the GPU for Whisper. About 1 Azure call per miss.
"""

from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

from langtutor.engine.checking import checker_for  # noqa: E402
from langtutor.engine.course import load_course  # noqa: E402
from langtutor.engine.session import PronScore, _sounds_alike, heard_other_item  # noqa: E402
from langtutor.engine.scheduler import PARAMS_SETTING  # noqa: E402
from langtutor.engine.store import Store  # noqa: E402
from langtutor.recordings import DEFAULT_DIR as RECORDINGS  # noqa: E402

log = logging.getLogger("tune_fsrs")


def candidates(db: sqlite3.Connection) -> list[sqlite3.Row]:
    return db.execute(
        "SELECT * FROM review_log WHERE rating = 1 AND response_kind = 'spoken' "
        "AND verdict IN ('wrong', 'near_miss') AND COALESCE(response, '') != '' ORDER BY id").fetchall()


def find_recording(stt, checker, folder: Path, response: str, used: set[Path], cache: dict) -> Path | None:
    """The first unused recording in the session whose transcript matches the logged response."""
    want = checker.normalise(response)
    for f in sorted(folder.iterdir()):
        # Only answers to a step: "say it again" tries (practice-*) came after the review.
        if f in used or f.suffix not in (".wav", ".ogg") or not f.name.startswith("step-"):
            continue
        if f not in cache:
            cache[f] = checker.normalise(stt.transcribe(f, language="es").text)
        if cache[f] == want:
            used.add(f)
            return f
    return None


def score(azure, audio: Path, text: str, locale: str) -> PronScore | None:
    from langtutor.server.app import to_16k_wav

    with tempfile.TemporaryDirectory() as tmp:
        wav = to_16k_wav(audio, Path(tmp) / "a.wav")
        for attempt in range(3):
            try:
                r = azure.assess(wav, text, locale=locale)
                break
            except Exception as e:  # 401/429 is Azure's free-tier throttling
                if attempt == 2:
                    log.warning("scoring failed: %s", e)
                    return None
                time.sleep(3)
    words = [{"word": w.word, "accuracy": w.accuracy, "error": w.error_type} for w in r.words]
    lowest = min((p.accuracy for w in r.words for p in w.phonemes), default=None)
    return PronScore(r.pronunciation, None, None, words, "", lowest)


def misheard(store: Store, course, profile) -> list[tuple[int, str]]:
    """(review id, why) for each miss that was the recognizer's."""
    from langtutor.speech import make_stt
    from langtutor.speech.azure_pronunciation import AzurePronunciation

    checker = checker_for(course.language_profile)
    stt, azure = None, AzurePronunciation()
    locale = profile.pronunciation.get("locale", "es-MX")
    out, used, cache = [], set(), {}
    for r in candidates(store.db):
        item = course.items.get(r["item_id"])
        accept = item.accept if item else ()
        res = checker.check(r["expected"], r["response"], accept=accept, spoken=True)
        if res.correct:
            out.append((r["id"], f"checker ({res.rule})"))
            continue
        if heard_other_item(course, checker, r["item_id"], [r["response"]]):
            continue  # another word the learner knows ("esta es" for este es): the score can't tell
        text = r["expected"].split(" / ")[0].replace("...", "").replace("…", "").strip()
        folders = list(RECORDINGS.glob(f"*-session-{r['session_id']}"))
        if not text or not folders or not azure.available():
            continue
        stt = stt or make_stt(profile)
        audio = find_recording(stt, checker, folders[0], r["response"], used, cache)
        if audio is None:
            continue
        pron = score(azure, audio, text, locale)
        if _sounds_alike(pron):
            out.append((r["id"], f"score {pron.overall:.0f} ({audio.name})"))
        time.sleep(1)
    return out


FIT_NEEDS = 512  # py-fsrs fits only with this many reviews of cards past learning; else defaults


def fit(store: Store) -> tuple[list[float] | None, int]:
    """Fitted parameters (None if there aren't enough reviews yet) and the number of reviews
    of cards past their learning steps, which is what the optimizer learns from."""
    from fsrs import Card, Rating, ReviewLog, Scheduler, State
    from fsrs.optimizer import Optimizer

    ids: dict[tuple[str, str], int] = {}
    logs = [ReviewLog(ids.setdefault((r["item_id"], r["facet"]), len(ids) + 1), Rating(r["rating"]),
                      datetime.fromisoformat(r["at"]), r["latency_ms"])
            for r in store.db.execute("SELECT * FROM review_log WHERE rating BETWEEN 1 AND 4 ORDER BY at")]
    fsrs, cards, usable = Scheduler(), {}, 0
    for lg in logs:
        card = cards.get(lg.card_id) or Card(due=lg.review_datetime)
        usable += card.state is State.Review
        cards[lg.card_id], _ = fsrs.review_card(card, lg.rating, lg.review_datetime)
    if usable < FIT_NEEDS:
        return None, usable
    return list(Optimizer(logs).compute_optimal_parameters()), usable


def rebuild(store: Store, parameters: list[float]) -> int:
    """Replay every card's reviews from its creation with `parameters`. Returns cards rebuilt."""
    from fsrs import Card, Rating, Scheduler

    fsrs = Scheduler(parameters=parameters, enable_fuzzing=False)
    n = 0
    for c in store.db.execute("SELECT item_id, facet, created_at FROM cards").fetchall():
        card = Card(due=datetime.fromisoformat(c["created_at"]))
        for r in store.db.execute("SELECT rating, at FROM review_log WHERE item_id = ? AND facet = ? "
                                  "AND rating BETWEEN 1 AND 4 ORDER BY at", (c["item_id"], c["facet"])):
            card, _ = fsrs.review_card(card, Rating(r["rating"]), datetime.fromisoformat(r["at"]))
        store.put_card(c["item_id"], c["facet"], card.to_dict(), card.due)
        n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/langtutor.db")
    ap.add_argument("--course", default="courses/es-VE")
    ap.add_argument("--apply", action="store_true", help="write the changes (back up the database first)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    load_dotenv(".env")

    from langtutor.profile import load_profile

    course = load_course(Path(args.course))
    store = Store(args.db)
    found = misheard(store, course, load_profile(course.language_profile))
    rows = {r["id"]: r for r in candidates(store.db)}
    print(f"{len(rows)} spoken misses; {len(found)} were the recognizer's:")
    for rid, why in found:
        r = rows[rid]
        print(f"  #{rid} lesson session {r['session_id']}: {r['expected']!r} heard {r['response']!r}: {why}")
    if not args.apply:
        print("Dry run: nothing changed. Add --apply to write.")
        return
    with store.db:
        store.db.executemany("UPDATE review_log SET rating = 3, verdict = 'misheard' WHERE id = ?",
                             [(rid,) for rid, _ in found])
    params, usable = fit(store)
    if params is None:
        from fsrs.scheduler import DEFAULT_PARAMETERS

        store.db.execute("DELETE FROM settings WHERE key = ?", (PARAMS_SETTING,))
        store.db.commit()
        params = list(DEFAULT_PARAMETERS)
        print(f"Not enough reviews to fit FSRS yet ({usable} of {FIT_NEEDS} past learning): "
              "keeping its defaults.")
    else:
        store.set_setting(PARAMS_SETTING, json.dumps(params))
        print(f"FSRS fitted to {usable} reviews:", [round(p, 4) for p in params])
    print(f"Rebuilt {rebuild(store, params)} cards.")


if __name__ == "__main__":
    main()
