import unicodedata
from datetime import date

import pytest

from app.folders import Activity, FolderNameError, parse_folder, upcoming_sunday


@pytest.mark.parametrize(
    ("folder", "held_on", "name"),
    [
        ("261220", date(2026, 12, 20), None),
        ("261223_달란트시장", date(2026, 12, 23), "달란트시장"),
        (" 261223 _ 달란트시장 ", date(2026, 12, 23), "달란트시장"),
        ("261220_성탄 발표회", date(2026, 12, 20), "성탄 발표회"),
        (unicodedata.normalize("NFD", "261223_달란트시장"), date(2026, 12, 23), "달란트시장"),
        ("270102_겨울_캠프", date(2027, 1, 2), "겨울_캠프"),
    ],
)
def test_parses_teacher_folder_names(folder: str, held_on: date, name: str | None) -> None:
    assert parse_folder(folder) == Activity(held_on, name)


@pytest.mark.parametrize("folder", ["달란트시장", "20261223_달란트시장", "261323_캠프", "260230_캠프", "261223", "261223_", "261220 사진"])
def test_rejects_names_outside_the_rule(folder: str) -> None:
    with pytest.raises(FolderNameError):
        parse_folder(folder)


def test_writes_folder_names() -> None:
    assert Activity(date(2026, 12, 20), None).folder_name == "261220"
    assert Activity(date(2026, 12, 23), "달란트시장").folder_name == "261223_달란트시장"


@pytest.mark.parametrize("name", ["", "  ", "a/b", "가" * 41])
def test_rejects_unusable_activity_names(name: str) -> None:
    with pytest.raises(FolderNameError):
        Activity(date(2026, 12, 23), name)


def test_upcoming_sunday_includes_today() -> None:
    assert upcoming_sunday(date(2026, 12, 20)) == date(2026, 12, 20)
    assert upcoming_sunday(date(2026, 12, 23)) == date(2026, 12, 27)
