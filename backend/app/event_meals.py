"""식수. 끼니마다 아이, 선생님, 따로 챙길 음식(알레르기가 있는 아이)의 수를 신청 기록에서 센다.

마감 시각이 지나면 그때의 인원을 고정하고, 이후 달라진 끼니만 따로 보여 준다. 식당 전달표에는 이름이 없다.
"""

import io
from collections import Counter
from datetime import datetime
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font
from psycopg.types.json import Jsonb

from app import signups
from app.db import Conn, Row

OTHER = "기타"
"""목록에 없는 알레르기. 직접 적은 글에는 이름이 있을 수 있어 전달표에 옮기지 않는다."""


def count(conn: Conn, event_id: int) -> dict[int, dict[str, Any]]:
    """지금 신청 기록으로 센 인원. 끼니의 번호로 찾는다."""
    found: dict[int, dict[str, Any]] = {
        meal["id"]: {"children": 0, "teachers": 0, "special": 0, "allergies": Counter()} for meal in signups.meals(conn, event_id)
    }
    for child in signups.live(conn, event_id):
        for meal_id in child["meals"]:
            found[meal_id]["children"] += 1
            if child["allergies"]:
                found[meal_id]["special"] += 1
                found[meal_id]["allergies"].update({item if item in signups.ALLERGIES else OTHER for item in child["allergies"]})
    for row in conn.execute("select unnest(meals) as meal_id from event_teachers where event_id = %s", (event_id,)):
        found[row["meal_id"]]["teachers"] += 1
    return {meal_id: {**counts, "allergies": dict(sorted(counts["allergies"].items()))} for meal_id, counts in found.items()}


def unanswered(conn: Conn, event: Row) -> int:
    """알레르기를 물었지만 동의하지 않아 답을 받지 않은 아이. 알레르기가 없는 아이와 구분해 사람이 확인한다."""
    if "allergies" not in (event["asks"] or []):
        return 0
    return sum(child["health_agreed"] is False for child in signups.live(conn, event["id"]))


def freeze(conn: Conn, now: datetime) -> None:
    """마감 시각이 지난 끼니의 인원을 고정한다. 신청을 고치기 전에 먼저 부른다."""
    due = conn.execute(
        """select distinct m.event_id from event_meals m join shown_events e using (event_id)
           where m.fixed is null and e.meals_lock_at <= %s""",
        (now,),
    ).fetchall()
    for event in due:
        for meal_id, counts in count(conn, event["event_id"]).items():
            conn.execute("update event_meals set fixed = %s where id = %s and fixed is null", (Jsonb(counts), meal_id))


def sheet(conn: Conn, event_id: int) -> list[dict[str, Any]]:
    """끼니마다 전달할 인원(counts)과, 마감 뒤에 달라졌을 때만 지금의 인원(changed_to)."""
    current = count(conn, event_id)
    fixed = {
        row["id"]: row["fixed"] for row in conn.execute("select id, fixed from event_meals where event_id = %s", (event_id,))
    }
    return [
        {
            **meal,
            "locked": fixed[meal["id"]] is not None,
            "counts": fixed[meal["id"]] or current[meal["id"]],
            "changed_to": current[meal["id"]] if fixed[meal["id"]] not in (None, current[meal["id"]]) else None,
        }
        for meal in signups.meals(conn, event_id)
    ]


def kitchen_file(event: Row, rows: list[dict[str, Any]]) -> bytes:
    """식당 전달표. 인원과 알레르기 개수만 있다."""
    book = Workbook()
    page = book.active
    page.title = "식당 전달표"
    header = ["날짜", "끼니", "아이", "선생님", "합계", "따로 챙길 음식", "알레르기"]
    bold = [1, 2]
    page.append([f"{event['name']} 식당 전달표"])
    page.append(header)
    for row in rows:
        page.append(_line(row, row["counts"]))
    changed = [row for row in rows if row["changed_to"]]
    if changed:
        page.append([])
        page.append(["마감 뒤 바뀐 끼니"])
        page.append(header)
        bold += [page.max_row - 1, page.max_row]
        for row in changed:
            page.append(_line(row, row["changed_to"]))
    for letter, width in zip("ABCDEFG", (14, 16, 8, 8, 8, 16, 40), strict=True):
        page.column_dimensions[letter].width = width
    return finish(book, bold)


def _line(meal: dict[str, Any], counts: dict[str, Any]) -> list[Any]:
    allergies = ", ".join(f"{name} {number}" for name, number in counts["allergies"].items())
    return [
        f"{meal['day'].month}월 {meal['day'].day}일", meal["name"], counts["children"], counts["teachers"],
        counts["children"] + counts["teachers"], counts["special"], allergies,
    ]


def finish(book: Workbook, bold: list[int]) -> bytes:
    page = book.active
    for number in bold:
        for cell in page[number]:
            cell.font = Font(bold=True)
    for line in page.iter_rows():
        for cell in line:
            if cell.data_type == "f":
                cell.data_type = "s"  # 사람이 적은 글이 '='로 시작해도 계산식으로 읽지 않는다.
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# 함께하는 선생님


def join(conn: Conn, event_id: int, teacher_id: int, meals: list[int]) -> None:
    conn.execute(
        """insert into event_teachers (event_id, teacher_id, meals) values (%s, %s, %s)
           on conflict (event_id, teacher_id) do update set meals = excluded.meals""",
        (event_id, teacher_id, signups.known_meals(conn, event_id, meals)),
    )


def leave(conn: Conn, event_id: int, teacher_id: int) -> None:
    conn.execute("delete from event_teachers where event_id = %s and teacher_id = %s", (event_id, teacher_id))


def teachers(conn: Conn, event_id: int) -> list[Row]:
    return conn.execute(
        """select t.id, t.name, e.meals from event_teachers e join teachers t on t.id = e.teacher_id
           where e.event_id = %s order by t.name, t.id""",
        (event_id,),
    ).fetchall()
