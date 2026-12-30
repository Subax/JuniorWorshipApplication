"""원고 읽기: docs/plan/예배_자막_입력_형식.md의 예시와 어긋난 글."""

from datetime import date

import pytest

from app import manuscript, songs

SONGS = """27년도 첫 예배, 첫 송리스트를 공유드립니다!

1. 내 안에 부어주소서
2. 파이터 - AR
3. 불을 내려주소서
4. 나는 예배자입니다 - Ekey
"""
SERMON = """2026. 12. 13. (주일) 주니어워십 설교

본문 : 눅 2:25-32
제목 : 무엇을 기다리고 있나요?

자료 1.
영상 / 전달 예정

자료 2.
여러분은 요즘 무엇을 기다리고 있나요? / 검은색 배경에 하얀 글씨로

자료 3.
예루살렘에 <시므온>이라는 한 사람이 있었습니다. (중략) (눅 2:25)

자료 4.
가상의 글입니다 (눅 2:28-30 _ 새번역
"""


def test_the_song_list_example() -> None:
    assert manuscript.kind_of(SONGS) == "songs"
    found = manuscript.read("songs", SONGS)
    assert [(song.title, song.marks) for song in found.songs] == [
        ("내 안에 부어주소서", []), ("파이터", ["AR"]), ("불을 내려주소서", []), ("나는 예배자입니다", ["Ekey"]),
    ]
    assert found.notes == ["27년도 첫 예배, 첫 송리스트를 공유드립니다!"]
    assert found.unsure == [] and all(not song.unsure for song in found.songs)


def test_the_sermon_example() -> None:
    assert manuscript.kind_of(SERMON) == "sermon"
    found = manuscript.read("sermon", SERMON)
    assert (found.held_on, found.passage, found.title) == (date(2026, 12, 13), "눅 2:25-32", "무엇을 기다리고 있나요?")
    video, question, simeon, closing = found.blocks
    assert (video.video, video.body, video.note) == (True, "", "전달 예정")
    assert (question.body, question.note) == ("여러분은 요즘 무엇을 기다리고 있나요?", "검은색 배경에 하얀 글씨로")
    assert manuscript.plain(simeon.body) == "예루살렘에 시므온이라는 한 사람이 있었습니다. (중략) (눅 2:25)"
    assert [part["text"] for part in manuscript.parts(simeon.body) if part["red"]] == ["시므온"]
    reference = manuscript.reference(closing.body)
    assert closing.body.endswith(")") and reference is not None
    assert (reference.passage, reference.version, reference.known) == ("눅 2:28-30", "새번역", True)
    assert all(not block.unsure for block in found.blocks)


@pytest.mark.parametrize(
    ("text", "title", "marks", "unsure"),
    [
        ("1) 가상 노래 - AR, E key", "가상 노래", ["AR", "E key"], 0),
        ("1. 가상 노래 - 두 번째 이야기", "가상 노래 - 두 번째 이야기", [], 1),
        ("1. 가상 노래 / 2절까지만", "가상 노래", [], 0),
        ("1. 그날-이후", "그날-이후", [], 0),
    ],
)
def test_song_lines(text: str, title: str, marks: list[str], unsure: int) -> None:
    [song] = manuscript.read("songs", text).songs
    assert (song.title, song.marks, len(song.unsure)) == (title, marks, unsure)


def test_unclear_lines_are_kept_with_a_reason() -> None:
    found = manuscript.read("songs", "1. 가상 하나\n- 가상 둘\n3. 가상 셋\n수고하셨습니다")
    assert [line for line, _ in found.unsure] == ["- 가상 둘"] and found.notes == ["수고하셨습니다"]
    assert "3번" in found.songs[1].unsure[0]

    found = manuscript.read("sermon", "제목 : 가상\n자료 1.\n사랑/소망을 배워요\n\n늦게 보내 죄송합니다\n자료 3. 붙여 쓴 글 / 크게\n뒤에 온 글")
    first, second = found.blocks
    assert first.body == "사랑/소망을 배워요\n늦게 보내 죄송합니다" and len(first.unsure) == 2
    assert second.body == "붙여 쓴 글\n뒤에 온 글" and second.note == "크게" and len(second.unsure) == 2

    nothing = manuscript.read("sermon", "제목 : 가상\n형식이 없는 글")
    assert nothing.blocks == [] and nothing.unsure[0][0] == "형식이 없는 글"


def test_a_file_from_an_old_notepad_opens() -> None:
    for encoding in ("utf-8", "utf-8-sig", "cp949", "utf-16"):
        assert manuscript.tidy(manuscript.decode("가상\r\n원고".encode(encoding))) == "가상\n원고"


def test_lyrics_split_by_blank_lines_or_by_count() -> None:
    lyrics = "하나\n둘\n셋\n\n\n넷  \n다섯"
    assert manuscript.split(lyrics) == ["하나\n둘\n셋", "넷\n다섯"]
    assert manuscript.split(lyrics, 2) == ["하나\n둘", "셋", "넷\n다섯"]


def test_titles_match_despite_spacing_and_marks() -> None:
    titles = [{"uuid": str(n), "title": title, "library": ""} for n, title in enumerate(["불을내려 주소서!", "가상의 저녁", "2026-12-20 파이터 2판"])]
    assert [item["exact"] for item in songs.candidates("불을 내려주소서", titles)] == [True]
    assert [item["exact"] for item in songs.candidates("파이터", titles)] == [True]
    assert songs.candidates("전혀 다른 노래", titles) == []


@pytest.mark.parametrize(
    ("line", "received", "held_on"),
    [
        ("1월 24일 송리스트입니다", date(2027, 1, 20), date(2027, 1, 24)),
        ("1/24 송리스트", date(2027, 1, 20), date(2027, 1, 24)),
        ("주니어 송리스트 (1/24)", date(2027, 1, 20), date(2027, 1, 24)),
        ("주니어 송리스트 1/24", date(2027, 1, 25), date(2027, 1, 24)),
        ("1월 3일 첫 예배", date(2026, 12, 30), date(2027, 1, 3)),
        ("12월 27일 마지막 예배", date(2027, 1, 2), date(2026, 12, 27)),
        ("2월 29일", date(2027, 2, 20), date(2028, 2, 29)),
        ("6/8박자 곡이 있어요", date(2027, 1, 20), None),
        ("13/40 연습", date(2027, 1, 20), None),
        ("27년도 첫 예배", date(2027, 1, 20), None),
    ],
)
def test_a_date_without_a_year_is_the_nearest_one(line: str, received: date, held_on: date | None) -> None:
    for kind, text in (("songs", f"{line}\n1. 가상의 아침"), ("sermon", f"{line}\n자료 1.\n가상의 글")):
        found = manuscript.read(kind, text, received)  # type: ignore[arg-type]
        assert found.held_on == held_on and found.notes == [line]


def test_a_full_date_wins_over_one_without_a_year() -> None:
    found = manuscript.read("songs", "1월 10일까지 확인해 주세요\n2027. 1. 24. 예배\n1. 가상의 아침", date(2027, 1, 5))
    assert found.held_on == date(2027, 1, 24)


@pytest.mark.parametrize(
    ("line", "title", "marks"),
    [
        ("가상 노래 (G)", "가상 노래", ["G"]),
        ("가상 노래(E키)", "가상 노래", ["E키"]),
        ("가상 노래 (Bb, AR)", "가상 노래", ["Bb", "AR"]),
        ("가상 노래 (느린 판) (F#m) - MR", "가상 노래 (느린 판)", ["F#m", "MR"]),
        ("가상 노래 (느린 판)", "가상 노래 (느린 판)", []),
        ("가상 노래 (God)", "가상 노래 (God)", []),
        ("(G)", "(G)", []),
    ],
)
def test_a_key_in_brackets_is_a_mark(line: str, title: str, marks: list[str]) -> None:
    [song] = manuscript.read("songs", f"1. {line}").songs
    assert (song.title, song.marks, song.unsure) == (title, marks, [])
