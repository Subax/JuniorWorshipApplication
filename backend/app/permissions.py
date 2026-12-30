"""누가 무엇을 볼 수 있는지. 권한을 묻는 곳은 모두 이 파일의 함수를 쓴다.

| 역할 | 아이 문서와 심방 기록 | 신청과 입금 |
| --- | --- | --- |
| 관리자 | 전체 | 수정 |
| 교역자(pastor) | 전체 | 보기 |
| 담임(homeroom) | 담당 반 | 없음 |
| 행사 담당(events) | 없음 | 수정 |
| 방송반(broadcast) | 없음 | 없음 |

행사 신청의 명단, 식수, 방 배정, 결산도 '신청과 입금'의 권한을 따른다. 행사 담당은 아이 문서 대신 신청서에 적은 항목만 본다.
내 끼니와 후기, 내가 쓴 영수증은 모든 선생님이 등록한다.
반의 대타를 맡은 선생님은 그날 하루 그 반의 출석과 안전 카드만 본다. 아이 문서, 사고 기록, 결석 돌봄은 열지 않는다.
"""

from datetime import date

from app.auth import Duty, Teacher
from app.db import Conn


def is_admin(me: Teacher) -> bool:
    return me.role == "admin"


def has(me: Teacher, *roles: Duty) -> bool:
    """관리자는 모든 역할의 일을 할 수 있다."""
    return is_admin(me) or any(role in me.roles for role in roles)


def sees_orders(me: Teacher) -> bool:
    return has(me, "events", "pastor")


def edits_orders(me: Teacher) -> bool:
    return has(me, "events")


def opens_every_child(me: Teacher) -> bool:
    return has(me, "pastor")


def opens_child(conn: Conn, me: Teacher, student_id: int) -> bool:
    if opens_every_child(me):
        return True
    return (
        conn.execute(
            """select 1 from students s join class_teachers c using (class_id)
               where s.id = %s and s.archived_on is null and c.teacher_id = %s""",
            (student_id, me.id),
        ).fetchone()
        is not None
    )


def covered_classes(conn: Conn, me: Teacher, day: date) -> list[str]:
    """그날 대타로 맡은 반의 이름."""
    rows = conn.execute(
        "select k.name from class_covers c join classes k on k.id = c.class_id where c.taken_by = %s and c.held_on = %s order by k.name, k.id",
        (me.id, day),
    )
    return [row["name"] for row in rows]
