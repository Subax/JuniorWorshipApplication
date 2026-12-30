"""누가 무엇을 할 수 있는지. 권한을 묻는 곳은 모두 이 파일의 함수를 쓴다.

모든 선생님은 역할과 맡은 반에 관계없이 모든 아이의 문서, 안전 카드, 결석 돌봄, 사고 기록, 심방 기록을 본다.
볼 때마다 누가 누구의 무엇을 봤는지 남긴다(db.log_view). 안부 연락과 사고 기록도 모든 선생님이 등록한다.
학생용 태블릿(deps.Me)과 교회 밖에 열린 서버(zones.py)에는 열지 않는다. 보관한 학생의 문서는 교역자와 관리자만 본다.

| 역할 | 아이 문서 수정 | 신청과 입금 |
| --- | --- | --- |
| 관리자 | 전체 | 수정 |
| 교역자(pastor) | 전체 | 보기 |
| 담임(homeroom) | 담당 반 | 없음 |
| 행사 담당(events) | 없음 | 수정 |
| 방송반(broadcast) | 없음 | 없음 |

행사 캘린더는 모든 선생님이 보고, 일정의 등록과 수정, 삭제는 행사 담당과 교역자, 관리자가 한다.
행사 신청의 명단, 식사 인원, 방 배정, 결산도 '신청과 입금'의 권한을 따른다. 내 식사와 후기, 내가 쓴 영수증은 모든 선생님이 등록한다.
관리자가 역할마다 숨긴 화면은 screens.py가 정하고 deps.Me가 막는다. 여기의 권한을 넓히지는 않는다.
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


def edits_calendar(me: Teacher) -> bool:
    return has(me, "events", "pastor")


def edits_every_child(me: Teacher) -> bool:
    return has(me, "pastor")


def edits_child(conn: Conn, me: Teacher, student_id: int) -> bool:
    if edits_every_child(me):
        return True
    return (
        conn.execute(
            """select 1 from students s join class_teachers c using (class_id)
               where s.id = %s and s.archived_on is null and c.teacher_id = %s""",
            (student_id, me.id),
        ).fetchone()
        is not None
    )


def my_classes(conn: Conn, me: Teacher, covering_on: date | None) -> list[int]:
    """담임인 반과 그날 대타로 맡은 반. 화면에서 먼저 보여 줄 반을 정하는 데만 쓴다. None이면 담임인 반만 찾는다."""
    rows = conn.execute(
        """select class_id from class_teachers where teacher_id = %(me)s
           union select class_id from class_covers where taken_by = %(me)s and held_on = %(day)s""",
        {"me": me.id, "day": covering_on},
    )
    return [row["class_id"] for row in rows]
