"""Answer checking, one checker per language or language and country.

Lesson code asks `checker_for("es-VE")` for an AnswerChecker and calls `check()`. The
pipeline is shared (base.py); a language overrides only the steps that depend on it
(spanish.py). To add a language, subclass BaseChecker and register it in CHECKERS.
"""

from __future__ import annotations

from langtutor.engine.checking.base import AnswerChecker, BaseChecker, CheckResult, Verdict
from langtutor.engine.checking.spanish import SpanishChecker, VenezuelanChecker

__all__ = ["AnswerChecker", "BaseChecker", "CheckResult", "Verdict", "SpanishChecker", "VenezuelanChecker",
           "checker_for"]

CHECKERS: dict[str, type[BaseChecker]] = {
    "es": SpanishChecker,
    "es-VE": VenezuelanChecker,
}


def checker_for(code: str) -> AnswerChecker:
    """The checker for a language profile's code: the exact one ("es-VE"), else the
    language's ("es"), else the neutral pipeline."""
    while code:
        if code in CHECKERS:
            return CHECKERS[code]()
        code = code.rpartition("-")[0]
    return BaseChecker()
