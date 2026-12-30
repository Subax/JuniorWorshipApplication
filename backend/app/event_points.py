"""행사 당일의 인원 확인. 버스와 끼니마다 온 아이를 태블릿에서 누른다.

태블릿에는 이름과 학년만 보낸다. 연락처, 알레르기, 입금 상태는 보내지 않는다.
"""

from typing import Any, Literal

from app import signups
from app.db import Conn, Row
from app.forms import Refused

Kind = Literal["bus", "meal"]


def listed(conn: Conn, event_id: int) -> list[dict[str, Any]]:
    """버스와 끼니마다 확인할 인원과 확인한 인원."""
    children = signups.live(conn, event_id)
    asks_bus = "bus" in signups.with_form(conn, event_id)["asks"]
    marks = _marks(conn, event_id)
    points: list[tuple[Kind, Row]] = [("bus", bus) for bus in buses(conn, event_id)]
    points += [("meal", meal) for meal in signups.meals(conn, event_id)]
    found = []
    for kind, point in points:
        expected = {child["number"] for child in _expected(children, kind, point["id"], asks_bus)}
        here = expected & marks.get((kind, point["id"]), set())
        found.append({"kind": kind, "id": point["id"], "name": point["name"], "day": point.get("day"), "expected": len(expected), "here": len(here)})
    return found


def people(conn: Conn, event_id: int, kind: Kind, point_id: int) -> list[dict[str, Any]]:
    _check(conn, event_id, kind, point_id)
    asks_bus = "bus" in signups.with_form(conn, event_id)["asks"]
    here = _marks(conn, event_id).get((kind, point_id), set())
    children = _expected(signups.live(conn, event_id), kind, point_id, asks_bus)
    return [
        {"number": child["number"], "name": child["child_name"], "grade": child["grade"], "here": child["number"] in here}
        for child in sorted(children, key=lambda child: (child["grade"] or 0, child["child_name"] or "", child["number"]))
    ]


def mark(conn: Conn, event_id: int, kind: Kind, point_id: int, number: int, here: bool, account_id: int) -> None:
    _check(conn, event_id, kind, point_id)
    if number not in {child["number"] for child in people(conn, event_id, kind, point_id)}:
        raise Refused("이 버스나 끼니를 신청한 아이가 아닙니다.")
    column = "bus_id" if kind == "bus" else "meal_id"
    if here:
        conn.execute(
            f"insert into event_marks (number, {column}, marked_by) values (%s, %s, %s) on conflict do nothing",
            (number, point_id, account_id),
        )
    else:
        conn.execute(f"delete from event_marks where number = %s and {column} = %s", (number, point_id))


def _expected(children: list[Row], kind: Kind, point_id: int, asks_bus: bool) -> list[Row]:
    """차량 이용을 묻지 않은 행사이면 모든 아이가 버스를 탄다고 본다."""
    if kind == "meal":
        return [child for child in children if point_id in child["meals"]]
    return [child for child in children if child["bus"] or not asks_bus]


def _marks(conn: Conn, event_id: int) -> dict[tuple[str, int], set[int]]:
    found: dict[tuple[str, int], set[int]] = {}
    for row in conn.execute(
        """select m.number, m.bus_id, m.meal_id from event_marks m join orders o using (number) join offers f on f.id = o.offer_id
           where f.event_id = %s""",
        (event_id,),
    ):
        point = ("bus", row["bus_id"]) if row["bus_id"] is not None else ("meal", row["meal_id"])
        found.setdefault(point, set()).add(row["number"])
    return found


def _check(conn: Conn, event_id: int, kind: Kind, point_id: int) -> None:
    points = buses(conn, event_id) if kind == "bus" else signups.meals(conn, event_id)
    if point_id not in {point["id"] for point in points}:
        raise Refused("버스나 끼니를 찾을 수 없습니다. 화면을 새로 열어 주세요.")


def buses(conn: Conn, event_id: int) -> list[Row]:
    return conn.execute("select id, name from event_buses where event_id = %s order by id", (event_id,)).fetchall()


def add_bus(conn: Conn, event_id: int, name: str) -> None:
    signups.with_form(conn, event_id)
    if conn.execute(
        "insert into event_buses (event_id, name) values (%s, %s) on conflict do nothing returning id", (event_id, name)
    ).fetchone() is None:
        raise Refused("이름이 같은 버스가 있습니다.")


def remove_bus(conn: Conn, event_id: int, bus_id: int) -> None:
    conn.execute("delete from event_buses where id = %s and event_id = %s", (bus_id, event_id))
