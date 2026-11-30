"""Check course vocabulary against a word-frequency list.

Uses wordfreq's Zipf scale (log10 of occurrences per billion words):
  ~7 = "que", "de";  6 = "pero", "también";  5 = "hola", "entonces";
  4 = still common (top few thousand);  <3.5 = uncommon / regional.

Reports, for each lesson item, its rarest word, flags low-frequency items, and
lists which of the most frequent Spanish words the course hasn't covered yet.

    python tools/check_frequency.py                 # es-VE course
    python tools/check_frequency.py --top 200       # coverage of top-200 words
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml
from wordfreq import top_n_list, zipf_frequency

LOW = 3.5  # below this, an item is "low-frequency"


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-záéíóúüñ]+", text.lower())]


def lesson_texts(lesson: dict) -> list[str]:
    """All Spanish text a learner hears in a lesson."""
    texts = [i["es"] for i in lesson.get("new_items", [])]
    texts += [l["es"] for l in lesson.get("dialogue", {}).get("lines", [])]
    texts += [c["es"] for c in lesson.get("connected_speech", [])]
    return texts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--course", default="courses/es-VE")
    ap.add_argument("--lang", default="es")
    ap.add_argument("--top", type=int, default=150, help="coverage check against top-N words")
    args = ap.parse_args()

    lessons = [
        yaml.safe_load(p.read_text(encoding="utf-8"))
        for p in sorted(Path(args.course, "lessons").glob("*.yaml"))
    ]
    seen: set[str] = set()
    n_items = n_low = 0
    for lesson in lessons:
        print(f"\nLesson {lesson['id']}: {lesson['title']}")
        for item in lesson.get("new_items", []):
            ws = words(item["es"]) or [""]
            rarest = min(ws, key=lambda w: zipf_frequency(w, args.lang))
            z = zipf_frequency(rarest, args.lang)
            tier = item.get("tier", "core")
            flag = ""
            if z < LOW and tier != "culture":
                flag = "  <-- low-frequency (mark tier: culture or replace)"
                n_low += 1
            n_items += 1
            print(f"  {z:4.1f}  {item['es']:<32} [{tier}] rarest: {rarest}{flag}")
        for text in lesson_texts(lesson):
            seen.update(words(text))

    top = top_n_list(args.lang, args.top)
    missing = [w for w in top if w not in seen]
    print(f"\n{n_items} items, {n_low} low-frequency without tier: culture")
    print(f"Top-{args.top} words heard so far: {args.top - len(missing)}/{args.top}")
    print("Not yet covered:", ", ".join(missing))


if __name__ == "__main__":
    main()
