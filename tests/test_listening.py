from functools import partial

from langtutor.engine import listening
from langtutor.engine.checking import Verdict, checker_for
from langtutor.speech.base import Transcript, Word

hear_and_check = partial(listening.hear_and_check, checker=checker_for("es-VE"))


class FakeSTT:
    """Returns canned text depending on whether a hint was given (real outputs from tests)."""

    name = "fake"

    def __init__(self, plain: str, hinted: str, unsure: tuple[str, ...] = ()):
        self.plain, self.hinted, self.unsure, self.calls = plain, hinted, unsure, []

    def transcribe(self, audio, language=None, hint=None):
        self.calls.append(hint)
        text = self.hinted if hint else self.plain
        words = [Word(0, 0, w, 0.3 if w in self.unsure else 0.95) for w in text.split()]
        return Transcript(language="es", language_probability=1.0, text=text, words=words)


def test_correct_first_pass_needs_no_hint():
    stt = FakeSTT("Hola, buenos días.", "Hola, buenos días. ¡Gracias!")
    heard = hear_and_check(stt, "x.wav", "hola, buenos días")
    assert heard.result.verdict is Verdict.CORRECT and not heard.used_hint
    assert stt.calls == [None]  # hint never used, so the made-up "¡Gracias!" can't appear


def test_hint_rescues_slang():
    sentence = "¡Épale, chamo! ¿Qué más? Yo estoy bien, pero estoy cansado. Bueno pues, nos vemos mañana."
    stt = FakeSTT(
        "Epa, le echamos. ¿Qué más? Yo estoy bien, pero estoy cansado. Bueno, pues nos vemos mañana.",
        "¡Épale, chamo! ¿Qué más? Yo estoy bien, pero estoy cansado. Bueno pues, nos vemos mañana.",
    )
    heard = hear_and_check(stt, "x.wav", sentence)
    assert heard.result.verdict is Verdict.CORRECT and heard.used_hint
    assert heard.first_text.startswith("Epa, le echamos")


def test_mistake_survives_the_hint():
    stt = FakeSTT("Buenos tardes.", "Buenos tardes .")
    heard = hear_and_check(stt, "x.wav", "buenas tardes")
    assert heard.result.verdict is Verdict.NEAR_MISS and not heard.used_hint


def test_wrong_answer_stays_wrong():
    stt = FakeSTT("yo estoy cansado.", "yo estoy cansado.")
    heard = hear_and_check(stt, "x.wav", "hola, buenos días")
    assert heard.result.verdict is Verdict.WRONG


def test_silence_is_not_retried():
    stt = FakeSTT("", "Hola.")
    heard = hear_and_check(stt, "x.wav", "hola")
    assert heard.result.verdict is Verdict.UNCLEAR and stt.calls == [None]


def test_made_up_ending_from_hint_is_dropped():
    # Real output: the hinted pass got the slang right but appended "N." (low confidence).
    sentence = "¡Épale, chamo! ¿Qué más?"
    stt = FakeSTT("Epa, le echamos. ¿Qué más?", "¡Épale, chamo! ¿Qué más? N.", unsure=("N.",))
    heard = hear_and_check(stt, "x.wav", sentence)
    assert heard.result.verdict is Verdict.CORRECT and heard.used_hint
