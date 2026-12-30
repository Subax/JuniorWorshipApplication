"""중복 학생 병합. 남길 학생(keep)에게 다른 학생(gone)의 기록을 모두 옮기고 gone을 지운다.

같은 자리에 두 값이 있을 때의 규칙
- 출석: 정시가 지각보다 우선. 도착 시각은 빠른 쪽. 한쪽만 결석이면 출석이 우선
- 달란트: 두 장부를 합침
- 동의: 둘 중 한 명이라도 있으면 유지. 단, 다른 쪽에서 서명 뒤에 철회했으면 철회가 우선
- 사진: 확인한 결과가 자동 분류보다 우선
- 아이 문서: 남길 학생의 값이 우선. 빈칸은 다른 문서로 채우고 알레르기는 합침. 이전 판본은 모두 옮김
- 태도, 그림 비밀번호, 반: 남길 학생의 값이 우선

학생을 가리키는 표를 새로 만들면 이 파일에 옮기는 줄을 추가한다. 빠뜨리면 시험이 실패한다.
"""

from typing import Any

from psycopg.types.json import Jsonb

from app import children
from app.auth import Teacher
from app.db import Conn, Row
from app.forms import Refused
from app.sources import KST
from app.students import CONSENT_TABLES, ConsentKind, withdraw


def both(conn: Conn, keep: int, gone: int) -> tuple[Row, Row]:
    rows = conn.execute(
        "select id, name, first_grade_year, class_id, archived_on from students where id = any(%s) order by id for update",
        ([keep, gone],),
    ).fetchall()
    if len(rows) != 2:
        raise Refused("서로 다른 학생 두 명을 선택해 주세요.")
    return (rows[0], rows[1]) if rows[0]["id"] == keep else (rows[1], rows[0])


def preview(conn: Conn, keep: int, gone: int) -> dict[str, Any]:
    both(conn, keep, gone)
    mine, other = children.current(conn, keep)[1], children.current(conn, gone)[1]
    counts = conn.execute(
        """select (select count(*)::int from attendance where student_id = %(id)s) as attendance,
                  (select balance + waiting from talent_wallets where student_id = %(id)s) as talents,
                  (select count(*)::int from photo_people where student_id = %(id)s and status in ('auto', 'confirmed')) as photos""",
        {"id": gone},
    ).fetchone()
    assert counts is not None
    return {**counts, "records": len(other.records), "conflicts": _document(mine, other)}


def merge(conn: Conn, keep_id: int, gone_id: int, me: Teacher) -> None:
    keep, gone = both(conn, keep_id, gone_id)
    ids = {"keep": keep_id, "gone": gone_id}
    for kind in CONSENT_TABLES:
        _consent(conn, ids, kind)
    _photos(conn, ids)
    for statement in (
        # 출석과 태도
        """insert into attendance (student_id, held_on, late, arrived_at)
             select %(keep)s, held_on, late, arrived_at from attendance where student_id = %(gone)s
           on conflict (student_id, held_on) do update set late = attendance.late and excluded.late,
             arrived_at = least(attendance.arrived_at, excluded.arrived_at)""",
        """insert into absences (student_id, held_on)
             select %(keep)s, held_on from absences where student_id = %(gone)s on conflict do nothing""",
        """delete from absences x using attendance a
             where x.student_id = %(keep)s and a.student_id = x.student_id and a.held_on = x.held_on""",
        """insert into attitudes (student_id, held_on, score, teacher_id)
             select %(keep)s, held_on, score, teacher_id from attitudes where student_id = %(gone)s on conflict do nothing""",
        "insert into awards (month, kind, student_id) select month, kind, %(keep)s from awards where student_id = %(gone)s on conflict do nothing",
        "update talent_entries set student_id = %(keep)s where student_id = %(gone)s",
        # 얼굴과 앨범
        "update face.templates set student_id = %(keep)s where student_id = %(gone)s",
        "update albums set student_id = %(keep)s where student_id = %(gone)s",
        """insert into picture_passwords (student_id, secret)
             select %(keep)s, secret from picture_passwords where student_id = %(gone)s on conflict do nothing""",
        # 결석 돌봄과 사고 기록
        # 기록의 번호가 바뀌므로 병합한 연락은 실행 취소할 수 없다.
        "update care_contacts set student_id = %(keep)s, record_id = null where student_id = %(gone)s",
        "update personal.incidents set student_id = %(keep)s where student_id = %(gone)s",
        # 신청
        "update personal.order_people set student_id = %(keep)s where student_id = %(gone)s",
        # 새 친구
        """insert into newcomers (student_id, since, mate_id)
             select %(keep)s, since, nullif(mate_id, %(keep)s) from newcomers where student_id = %(gone)s
           on conflict (student_id) do update set since = least(newcomers.since, excluded.since),
             mate_id = coalesce(nullif(newcomers.mate_id, %(gone)s), excluded.mate_id)""",
        # 같은 주차를 한쪽만 마쳤으면 마친 기록을 남긴다.
        """insert into welcome_weeks (student_id, week, teacher_id, started_at, completed_at, completed_by, completer, on_tablet)
             select %(keep)s, week, teacher_id, started_at, completed_at, completed_by, completer, on_tablet
             from welcome_weeks where student_id = %(gone)s
           on conflict (student_id, week) do update set completed_at = excluded.completed_at, completed_by = excluded.completed_by,
             completer = excluded.completer, on_tablet = excluded.on_tablet where welcome_weeks.completed_at is null""",
        "update newcomers set mate_id = nullif(%(keep)s, student_id) where mate_id = %(gone)s",
    ):
        conn.execute(statement, ids)
    _documents(conn, keep_id, gone_id, me)
    conn.execute(
        "update students set class_id = coalesce(class_id, %s), archived_on = %s where id = %s",
        (gone["class_id"], keep["archived_on"] if gone["archived_on"] else None, keep_id),
    )
    conn.execute("delete from students where id = %s", (gone_id,))


def _consent(conn: Conn, ids: dict[str, int], kind: ConsentKind) -> None:
    """한쪽만 동의한 상태라면, 다른 쪽에서 서명한 날 이후에 철회했는지 확인한다."""
    table = CONSENT_TABLES[kind]
    signed = {
        row["student_id"]: row["signed_on"]
        for row in conn.execute(f"select student_id, signed_on from {table} where student_id = any(%s)", (list(ids.values()),))
    }
    if len(signed) == 1:
        [(holder, day)] = signed.items()
        other = ids["gone"] if holder == ids["keep"] else ids["keep"]
        withdrawn = conn.execute("select audit.withdrawn_at(%s, %s) as at", (kind, other)).fetchone()
        if withdrawn and withdrawn["at"] and withdrawn["at"].astimezone(KST).date() >= day:
            withdraw(conn, holder, kind)
    conn.execute(
        f"""insert into {table} (student_id, signed_on) select %(keep)s, signed_on from {table} where student_id = %(gone)s
            on conflict (student_id) do update set signed_on = greatest({table}.signed_on, excluded.signed_on)""",
        ids,
    )


def _photos(conn: Conn, ids: dict[str, int]) -> None:
    # 한 사진에 둘 다 있으면 얼굴 하나는 다른 아이다. 고르지 않은 얼굴은 보호자 앨범에서 흐려지도록 위치를 남긴다.
    rank = "case {}.status when 'confirmed' then 0 when 'auto' then 1 when 'ask' then 2 else 3 end"
    pairs = conn.execute(
        f"""select k.photo_id, {rank.format('g')} < {rank.format('k')} as take_gone, k.box as keep_box, g.box as gone_box
            from photo_people k join photo_people g using (photo_id)
            where k.student_id = %(keep)s and g.student_id = %(gone)s""",
        ids,
    ).fetchall()
    for pair in pairs:
        loser = ids["keep"] if pair["take_gone"] else ids["gone"]
        left, used = pair["keep_box"], pair["gone_box"]
        if not pair["take_gone"]:
            left, used = used, left
        conn.execute("delete from photo_people where photo_id = %s and student_id = %s", (pair["photo_id"], loser))
        if left is not None and left != used:
            conn.execute(
                "update photos set unknown_faces = unknown_faces + 1, unknown_boxes = unknown_boxes || %s where id = %s",
                (Jsonb([left]), pair["photo_id"]),
            )
    conn.execute("update photo_people set student_id = %(keep)s where student_id = %(gone)s", ids)


def _document(mine: children.ChildDocument, other: children.ChildDocument) -> list[str]:
    """other의 값으로 mine의 빈칸을 채우고, 서로 달라서 mine의 값을 남긴 칸의 이름을 돌려준다."""
    conflicts = []
    for name, form in children.SECTIONS.items():
        ours, theirs = getattr(mine, name), getattr(other, name)
        for field, info in form.model_fields.items():
            a, b = getattr(ours, field), getattr(theirs, field)
            if field == "allergies" and a is not None and b is not None:
                setattr(ours, field, list(dict.fromkeys([*a, *b])))
            elif a is None:
                setattr(ours, field, b)
            elif b is not None and a != b:
                conflicts.append(str(info.title))
    mine.custom = other.custom | mine.custom
    return conflicts


def _documents(conn: Conn, keep: int, gone: int, me: Teacher) -> None:
    latest, mine = children.current(conn, keep)
    theirs, other = children.current(conn, gone)
    if theirs == 0:
        return
    conn.execute(
        """update personal.child_revisions set student_id = %s, revision = revision + %s, change = '합치기 전 중복 문서: ' || change
           where student_id = %s""",
        (keep, latest, gone),
    )
    _document(mine, other)
    revision = latest + theirs + 1
    moved = [record.model_copy(update={"id": f"R-{revision}-{number}"}) for number, record in enumerate(other.records)]
    mine.records = sorted([*mine.records, *moved], key=lambda record: record.date, reverse=True)
    children.save(conn, keep, revision - 1, mine, "중복 학생 문서 합침", me)
