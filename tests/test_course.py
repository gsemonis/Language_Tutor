from pathlib import Path

from langtutor.engine.course import Course, Item, Lesson, load_course, validate

COURSE = Path("courses/es-VE")


def test_real_course_is_valid():
    course = load_course(COURSE)
    assert validate(course) == []
    assert sum(1 for it in course.items.values() if it.lesson_id <= 6) == 58  # unit 1
    assert course.item("buenos-dias").es == "buenos días"
    assert course.item("no").es == "no"  # quoted: unquoted `no` would load as False


def test_items_up_to():
    course = load_course(COURSE)
    ids = [it.id for it in course.items_up_to(2)]
    assert "hola" in ids and "chevere" in ids and "mucho-gusto" not in ids


def _course(items):
    lesson = Lesson(id=1, unit=1, title="t", goals=[], new_items=items, connected_speech=[])
    return Course(path=Path("."), title="t", raw={}, lessons={1: lesson})


def test_validate_catches_bad_ids():
    problems = validate(_course([Item("", "a", "a", 1), Item("Bad Id", "b", "b", 1),
                                 Item("x", "c", "c", 1), Item("x", "d", "d", 1)]))
    assert any("missing id" in p for p in problems)
    assert any("must be lowercase" in p for p in problems)
    assert any("duplicate id 'x'" in p for p in problems)


def test_personalise_and_name_setting():
    from langtutor.engine.course import personalise
    from langtutor.engine.store import Store

    store = Store(":memory:")
    assert store.get_setting("learner_name") is None  # first run: the app asks
    store.set_setting("learner_name", "Ana")
    assert personalise("Mucho gusto, me llamo {name}.", store.get_setting("learner_name")) == "Mucho gusto, me llamo Ana."
    assert personalise("Hola, {name}.", None) == "Hola, {name}."
