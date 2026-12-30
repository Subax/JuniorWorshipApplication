"""학생 명단 관리: 수정, 반 이동, 진급, 보관, 영구 삭제, 동의 철회."""

from typing import Any, Literal, LiteralString

from app.db import Conn, Row
from app.deps import today
from app.forms import Refused

ConsentKind = Literal["photo", "face"]
"""photo는 활동 사진 분류, face는 태블릿 얼굴 인증. 서로 따로 동의받는다."""
CONSENT_TABLES: dict[ConsentKind, LiteralString] = {"photo": "photo_consents", "face": "face_login_consents"}


def move(conn: Conn, student_ids: list[int], class_id: int | None) -> None:
    if class_id is not None and not conn.execute("select 1 from classes where id = %s", (class_id,)).fetchone():
        raise Refused("반을 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    _require(conn, student_ids)
    conn.execute("update students set class_id = %s where id = any(%s)", (class_id, student_ids))


def archive(conn: Conn, student_ids: list[int]) -> None:
    _require(conn, student_ids)
    conn.execute("update students set archived_on = %s where id = any(%s)", (today(), student_ids))


def unarchive(conn: Conn, student_ids: list[int]) -> None:
    conn.execute("update students set archived_on = null where id = any(%s)", (student_ids,))


def archived(conn: Conn) -> list[Row]:
    return conn.execute(
        """select s.id, s.name, %s - s.first_grade_year + 1 as grade, s.archived_on, k.name as class_name
           from students s left join classes k on k.id = s.class_id
           where s.archived_on is not null order by s.archived_on desc, s.name, s.id""",
        (today().year,),
    ).fetchall()


def promotion(conn: Conn, year: int, top_grade: int) -> dict[str, Any]:
    """그해의 학년으로 나눈 명단. 학년은 연도에서 계산하므로 반만 새로 정하면 된다."""
    rows = conn.execute(
        """select s.id, s.name, %s - s.first_grade_year + 1 as grade, s.class_id, k.name as class_name
           from students s left join classes k on k.id = s.class_id
           where s.archived_on is null order by grade, s.name, s.id""",
        (year,),
    ).fetchall()
    return {
        "year": year,
        "students": [row for row in rows if row["grade"] <= top_grade],
        "graduates": [row for row in rows if row["grade"] > top_grade],
    }


def withdraw(conn: Conn, student_id: int, kind: ConsentKind) -> None:
    """사진 태그와 앨범은 외래 키로 함께 삭제된다. 얼굴 특징값은 남은 동의가 없으면 바로 삭제한다."""
    if kind == "photo":
        # 다른 보호자의 앨범에서 이 학생의 얼굴이 흐려지도록 위치만 남긴다.
        conn.execute(
            """update photos p set unknown_faces = unknown_faces + 1,
                 unknown_boxes = unknown_boxes || jsonb_build_array(to_jsonb(pp.box))
               from photo_people pp where pp.photo_id = p.id and pp.student_id = %s
                 and pp.status in ('auto', 'confirmed', 'ask') and pp.box is not null""",
            (student_id,),
        )
    conn.execute(f"delete from {CONSENT_TABLES[kind]} where student_id = %s", (student_id,))
    conn.execute(
        """delete from face.templates f where f.student_id = %s
             and not exists (select 1 from photo_consents c where c.student_id = f.student_id)
             and not exists (select 1 from face_login_consents c where c.student_id = f.student_id)""",
        (student_id,),
    )


def erase(conn: Conn, student_id: int) -> None:
    """모든 기록을 지운다. 되돌릴 수 없다. 최근 백업에는 최대 14일 동안 남는다."""
    withdraw(conn, student_id, "photo")
    withdraw(conn, student_id, "face")
    batches = conn.execute(
        "select distinct batch_id from talent_entries where student_id = %s", (student_id,)
    ).fetchall()
    conn.execute("delete from students where id = %s", (student_id,))
    # 한 명에게 준 달란트 기록에는 이름이 적혀 있으므로 함께 지운다.
    conn.execute(
        """delete from talent_batches b where b.id = any(%s)
             and not exists (select 1 from talent_entries e where e.batch_id = b.id)""",
        ([row["batch_id"] for row in batches],),
    )


def _require(conn: Conn, student_ids: list[int]) -> None:
    found = conn.execute(
        "select count(*) as n from students where id = any(%s) and archived_on is null", (student_ids,)
    ).fetchone()
    if found is None or found["n"] != len(set(student_ids)):
        raise Refused("명단에 없는 학생이 있습니다. 화면을 새로 열어 주세요.")
