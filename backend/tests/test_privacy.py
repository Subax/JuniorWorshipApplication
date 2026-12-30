import pytest

from app.privacy import NameCheck

CHECK = NameCheck(["김하나", "가상 하늘", "허준", "남궁민수"])


@pytest.mark.parametrize("text", ["김하나", "김하나가 왔음", "김 하나", "가상하늘이", "허준이", "01000001234", "010 0000 1234", "02-000-1234"])
def test_full_names_and_phone_numbers_are_certain(text: str) -> None:
    assert CHECK.find(f"오늘 {text}").sure


@pytest.mark.parametrize(("text", "found"), [("하나가 웃음", ["하나가"]), ("민수에게 전달", ["민수에게"]), ("민수에게도 전달", ["민수에게도"]), ("민수입니다", ["민수입니다"]), ("하나님의 사랑", []), ("허준비", [])])
def test_given_names_are_only_suspected(text: str, found: list[str]) -> None:
    result = CHECK.find(text)
    assert (result.sure, result.maybe) == ([], found)


def test_ordinary_numbers_are_not_phone_numbers() -> None:
    assert CHECK.find("2026-12-30에 예산 1,500,000원, 참석 0명").sure == []
    assert NameCheck([]).find("아무 글").sure == []
