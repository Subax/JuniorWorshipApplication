"""갤러리의 여섯 가지 보기. 보기를 추가할 때는 VIEWS에 한 항목만 추가한다."""

from dataclasses import dataclass
from enum import StrEnum
from typing import LiteralString

from app.db import Conn, Row

PAGE = 60


class By(StrEnum):
    DATE = "date"
    YEAR = "year"
    GRADE = "grade"
    PERSON = "person"
    UPLOADER = "uploader"
    ACTIVITY = "activity"


@dataclass(frozen=True)
class _View:
    key: LiteralString
    label: LiteralString
    order: LiteralString
    joins: LiteralString = ""


_PEOPLE: LiteralString = "join tagged_people pp on pp.photo_id = p.id"

VIEWS: dict[By, _View] = {
    By.DATE: _View("a.folder_name", "a.folder_name", "max(a.held_on) desc, 1"),
    By.YEAR: _View("extract(year from a.held_on)::int::text", "extract(year from a.held_on)::int || '년'", "1 desc"),
    By.GRADE: _View(
        "g.grade::text",
        "g.grade || '학년'",
        "min(g.grade)",
        # 사진을 찍은 해의 학년으로 묶는다. 진급해도 지난 사진의 학년은 바뀌지 않는다.
        _PEOPLE
        + """ join students s on s.id = pp.student_id
              cross join lateral (select extract(year from a.held_on)::int - s.first_grade_year + 1 as grade) g""",
    ),
    By.PERSON: _View(
        "s.id::text", "s.name", "2, 1", _PEOPLE + " join students s on s.id = pp.student_id and s.archived_on is null"
    ),
    By.UPLOADER: _View(
        "u.id::text",
        "coalesce(t.name, u.display_name)",
        "2, 1",
        "join uploaders u on u.id = p.uploader_id left join teachers t on t.google_email = u.email",
    ),
    By.ACTIVITY: _View("coalesce(a.name, '')", "coalesce(a.name, '주일예배')", "max(a.held_on) desc, 1"),
}

_FROM: LiteralString = "from shown_photos p join activities a on a.id = p.activity_id "
_NEWEST: LiteralString = "a.held_on desc, a.folder_name, coalesce(p.taken_at, p.uploaded_at) desc, p.id desc"


def groups(conn: Conn, by: By) -> list[Row]:
    view = VIEWS[by]
    return conn.execute(
        f"""select {view.key} as key, {view.label} as label, count(distinct p.id)::int as count,
              (array_agg(p.id order by {_NEWEST}))[1] as cover,
              max(a.held_on) as latest
            {_FROM} {view.joins} group by 1, 2 order by {view.order}"""
    ).fetchall()


def photos(conn: Conn, by: By, key: str, offset: int) -> list[Row]:
    view = VIEWS[by]
    return conn.execute(
        f"""select p.id, p.width, p.height, a.folder_name, a.held_on, a.name as activity
            {_FROM} where p.id in (
              select p.id {_FROM} {view.joins} where {view.key} = %s
            ) order by {_NEWEST} limit {PAGE} offset %s""",
        (key, offset),
    ).fetchall()


def photo(conn: Conn, photo_id: int) -> Row | None:
    found = conn.execute(
        """select p.id, p.file_name, p.drive_link, p.taken_at, p.uploaded_at, p.unknown_faces, a.folder_name,
              coalesce(t.name, u.display_name) as uploader
           from shown_photos p join activities a on a.id = p.activity_id
           join uploaders u on u.id = p.uploader_id left join teachers t on t.google_email = u.email
           where p.id = %s""",
        (photo_id,),
    ).fetchone()
    if found is None:
        return None
    found["people"] = conn.execute(
        """select s.id, s.name from tagged_people pp join students s on s.id = pp.student_id
           where pp.photo_id = %s order by s.name, s.id""",
        (photo_id,),
    ).fetchall()
    return found


def people(conn: Conn, photo_id: int) -> list[int]:
    """사진에 나온 아이의 번호."""
    return [row["student_id"] for row in conn.execute("select student_id from tagged_people where photo_id = %s", (photo_id,))]


def to_review(conn: Conn) -> list[Row]:
    return conn.execute(
        """select pp.photo_id, pp.student_id, s.name, pp.box, p.width, p.height
           from photo_people pp join students s on s.id = pp.student_id join shown_photos p on p.id = pp.photo_id
           where pp.status = 'ask' and s.archived_on is null order by pp.photo_id desc, pp.score desc limit 100"""
    ).fetchall()


def tag(conn: Conn, photo_id: int, student_id: int, present: bool | None) -> None:
    if present is None:
        conn.execute(
            """update photo_people set status = 'ask'
               where photo_id = %s and student_id = %s and box is not null""",
            (photo_id, student_id),
        )
        return
    conn.execute(
        """insert into photo_people (photo_id, student_id, status) values (%s, %s, %s)
           on conflict (photo_id, student_id) do update set status = excluded.status""",
        (photo_id, student_id, "confirmed" if present else "rejected"),
    )
