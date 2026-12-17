"""Validate a course: item ids (present, well-formed, unique), tiers, references.

    python tools/check_course.py                     # courses/es-VE
    python tools/check_course.py --course courses/es-VE
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langtutor.engine.course import load_course, validate  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--course", default="courses/es-VE")
    args = ap.parse_args()

    course = load_course(Path(args.course))
    problems = validate(course)
    n_items = len(course.items)
    if problems:
        print(f"{len(problems)} problem(s) in {args.course}:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(f"OK: {len(course.lessons)} lessons, {n_items} items, all ids unique.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
