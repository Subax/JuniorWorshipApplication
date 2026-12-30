from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import BACKEND, load_church
from app.textbook import Quiz, Video, fill_names, read_textbook
from conftest import World

WEEKS = load_church(BACKEND / "church.toml").welcome
QUIZZES = [page for week in WEEKS for page in week.pages if isinstance(page, Quiz)]


def quiz(*correct: bool) -> dict[str, Any]:
    choices = [{"text": f"보기 {n}", "why": "설명", "correct": right} for n, right in enumerate(correct)]
    return {"kind": "quiz", "question": "문제", "choices": choices}


def test_four_weeks_each_end_with_a_message_and_have_a_quiz() -> None:
    assert [week.title for week in WEEKS] == ["만나서 반가워요", "우리는 주니어워십", "우리가 함께하는 교회", "이제 우리는 한 가족"]
    for week in WEEKS:
        kinds = [page.kind for page in week.pages]
        assert "quiz" in kinds and "talk" in kinds
        assert kinds[-1] == "finish" and kinds.count("finish") == 1


def test_answers_are_spread_over_the_four_places() -> None:
    places = Counter(next(n for n, choice in enumerate(quiz.choices) if choice.correct) for quiz in QUIZZES)
    assert set(places) == {0, 1, 2, 3}
    assert max(places.values()) <= len(QUIZZES) / 2


@pytest.mark.parametrize("correct", [(True, False, False), (False,) * 4, (True, True, False, False)])
def test_quiz_needs_four_choices_and_one_answer(correct: tuple[bool, ...]) -> None:
    with pytest.raises(ValidationError):
        Quiz.model_validate(quiz(*correct))


def test_every_video_in_the_textbook_exists() -> None:
    files = [page.file for week in WEEKS for page in week.pages if isinstance(page, Video)]
    assert files
    for file in files:
        assert (BACKEND.parent / "frontend" / "public" / "videos" / file).is_file()


def test_church_and_ministry_names_are_filled_in(tmp_path: Path) -> None:
    book = tmp_path / "book.toml"
    book.write_text(
        '[[weeks]]\ntitle = "{부서}"\nguide = "{교회}"\nmessage = "환영"\n'
        '[[weeks.pages]]\nkind = "finish"\ntitle = "끝"\n',
        encoding="utf-8",
    )
    [week] = fill_names(read_textbook(book), "새교회", "어린이부").weeks
    assert (week.title, week.guide) == ("어린이부", "새교회")


def test_a_church_can_bring_its_own_textbook(tmp_path: Path) -> None:
    church = tmp_path / "church.toml"
    church.write_text((BACKEND / "church.toml").read_text(encoding="utf-8"), encoding="utf-8")
    assert load_church(church).welcome == WEEKS
    (tmp_path / "textbook.toml").write_text(
        '[[weeks]]\ntitle = "우리 교회 교재"\nguide = "안내"\nmessage = "환영"\n[[weeks.pages]]\nkind = "finish"\ntitle = "끝"\n',
        encoding="utf-8",
    )
    assert [week.title for week in load_church(church).welcome] == ["우리 교회 교재"]


def test_tablet_reads_the_textbook_but_a_visitor_cannot(world: World) -> None:
    tablet: TestClient = world.client("tablet", role="tablet")
    weeks = tablet.get("/api/textbook").json()
    assert len(weeks) == 4
    assert {choice["correct"] for page in weeks[0]["pages"] if page["kind"] == "quiz" for choice in page["choices"]} == {True, False}
    assert world.visitor().get("/api/textbook").status_code == 401
