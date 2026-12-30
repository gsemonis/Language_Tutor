import pytest

from langtutor.engine.checking import BaseChecker, SpanishChecker, Verdict, VenezuelanChecker, checker_for

check = checker_for("es-VE").check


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
        # A phone number said digit by digit (lesson 10, real Whisper output)
        ("Mi número es cero cuatro catorce, cinco uno dos, doce, veinte.",
         "Mi número es cero, cuatro, uno, cuatro, cinco, uno, dos, uno, dos, dos, cero.", True, Verdict.CORRECT, "numbers"),
        ("Mi número es cero cuatro catorce, cinco uno dos, doce, veinte.",
         "Mi número es cero, cuatro, uno, cuatro, cinco, uno, dos, uno, dos, dos, uno.", True, Verdict.WRONG, "none"),  # one digit off
        ("doce", "uno dos", True, Verdict.WRONG, "none"),  # short numbers: the word is the point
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
    assert r.verdict is Verdict.CORRECT and (r.note, r.matched) == ("accents", "está")


def test_typed_answer_gets_no_phonetic_leniency():
    assert check("hola", "ola", spoken=False).verdict is Verdict.NEAR_MISS


def test_near_miss_marks_differing_word():
    assert check("buenas tardes", "buenos tardes").differing == ["buenas"]


@pytest.mark.parametrize("code, cls", [
    ("es-VE", VenezuelanChecker), ("es-MX", SpanishChecker), ("es", SpanishChecker), ("en-US", BaseChecker), ("", BaseChecker),
])
def test_checker_falls_back_from_country_to_language_to_neutral(code, cls):
    assert type(checker_for(code)) is cls


def test_venezuelan_sounds_stay_out_of_other_checkers():
    for expected, said in (("estoy cansado", "ehtoy cansao"), ("dos", "do")):
        assert checker_for("es-VE").check(expected, said).rule == "phonetic"
        assert checker_for("es").check(expected, said).verdict is not Verdict.CORRECT
    assert checker_for("es").check("vamos", "bamos").rule == "phonetic"  # true in all Spanish


def test_neutral_checker_has_no_spanish_rules():
    neutral = checker_for("en-US")
    assert neutral.check("he likes coffee", "He likes coffee.").verdict is Verdict.CORRECT
    for expected, said in (("he likes coffee", "he like coffee"), ("two dogs", "two dog"), ("very", "berry")):
        assert neutral.check(expected, said).verdict is not Verdict.CORRECT


@pytest.mark.parametrize("said", ["S. D.", "Sd.", "Es D.", "S.D."])
def test_letters_written_by_speech_recognition_are_read_as_sounds(said):
    # Whisper writes a short "es de" as letters, even for the teacher's own clip (lesson 10).
    r = check("es de...", said)
    assert r.verdict is Verdict.CORRECT and r.rule == "letters"


def test_letters_for_a_different_sound_stay_a_near_miss():
    assert check("es de...", "S. T.").verdict is Verdict.NEAR_MISS  # es te: one sound off
    assert check("es de...", "Este.").verdict is not Verdict.CORRECT  # a real word, said differently


def test_letters_aren_t_read_as_sounds_in_other_languages():
    assert checker_for("en-US").check("es de", "S. D.").verdict is not Verdict.CORRECT
