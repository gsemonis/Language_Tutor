import pytest

from langtutor.engine.checking import Verdict, check


@pytest.mark.parametrize(
    "expected, response, spoken, verdict, rule",
    [
        ("hola", "Hola.", True, Verdict.CORRECT, "exact"),
        ("¡Épale, chamo!", "Epa, lechamo", True, Verdict.CORRECT, "spaces"),  # real Whisper output
        ("Yo estoy cansado", "yo ehtoy cansao", True, Verdict.CORRECT, "phonetic"),
        ("hola", "ola", True, Verdict.CORRECT, "phonetic"),
        ("vamos", "bamos", True, Verdict.CORRECT, "phonetic"),
        ("con permiso", "Compermiso.", True, Verdict.CORRECT, "phonetic"),  # n before p is said m
        ("un beso", "um beso", True, Verdict.CORRECT, "phonetic"),
        ("con permiso", "compermiso", False, Verdict.NEAR_MISS, "near"),  # typed: still spelled with n
        ("seis", "6", True, Verdict.CORRECT, "numbers"),  # Whisper writes numbers as digits
        ("mi número es cero cuatro catorce, quince, veinte", "Mi número es 0414-15-20.", True, Verdict.CORRECT, "numbers"),
        ("somos doce", "Somos 12.", True, Verdict.CORRECT, "numbers"),
        ("somos doce", "Somos 11.", True, Verdict.NEAR_MISS, "near"),
        ("seis", "6", False, Verdict.WRONG, "none"),  # typed: the word is the point
        ("me llamo...", "Me llamo Gabriel", True, Verdict.CORRECT, "exact"),
        ("¿cómo se dice ... en español?", "como se dice dog en español", True, Verdict.CORRECT, "exact"),
        ("encantado / encantada", "encantada", True, Verdict.CORRECT, "exact"),
        ("buenas tardes", "buenos tardes", True, Verdict.NEAR_MISS, "near"),
        ("año", "ano", False, Verdict.CORRECT, "enye"),  # typed without ñ: right, with a note
        ("año", "ano", True, Verdict.NEAR_MISS, "near"),  # said: ñ is a different sound
        ("gracias", "perro", True, Verdict.WRONG, "none"),
        ("no", "sí", True, Verdict.WRONG, "none"),
        ("hola", "", True, Verdict.UNCLEAR, "empty"),
    ],
)
def test_check(expected, response, spoken, verdict, rule):
    r = check(expected, response, spoken=spoken)
    assert (r.verdict, r.rule) == (verdict, rule)


def test_accept_list():
    assert check("chao", "adiós", accept=("adiós",)).verdict is Verdict.CORRECT


def test_typed_missing_accent_is_correct_with_note():
    r = check("está", "esta", spoken=False)
    assert r.verdict is Verdict.CORRECT and "está" in r.note


def test_typed_answer_gets_no_phonetic_leniency():
    assert check("hola", "ola", spoken=False).verdict is Verdict.NEAR_MISS


def test_near_miss_marks_differing_word():
    assert check("buenas tardes", "buenos tardes").differing == ["buenas"]
