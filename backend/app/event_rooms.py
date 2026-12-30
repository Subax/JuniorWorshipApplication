"""방과 조 배정. 학년과 성별로 초안을 만들고 선생님이 옮긴다. 다시 만들어도 사람이 정한 것은 그대로 둔다.

- 방: 성별을 나누고 가까운 학년끼리. 성별을 받지 않은 행사이면 나누지 못한 사실을 화면에 알린다.
- 조: 학년과 성별이 고르게 섞이도록.
"""

from typing import Any, Literal

from app import signups
from app.db import Conn, Row
from app.forms import Refused

Kind = Literal["room", "team"]
NO_GENDER = "성별을 받지 않은 행사입니다. 방 배정 초안은 성별을 나누지 않으므로 직접 확인해 주세요."


def draft(conn: Conn, event_id: int, kind: Kind, size: int) -> None:
    """size는 한 방이나 한 조의 최대 인원."""
    conn.execute("select 1 from events where id = %s for update", (event_id,))
    asks_gender = "gender" in signups.with_form(conn, event_id)["asks"]
    keep_size(conn, event_id, kind, size)
    children = {child["number"]: child for child in signups.live(conn, event_id)}
    conn.execute(
        """delete from event_places p using orders o join offers f on f.id = o.offer_id
           where o.number = p.number and f.event_id = %s and p.kind = %s and (not p.by_hand or not p.number = any(%s))""",
        (event_id, kind, list(children)),
    )
    conn.execute(
        """delete from event_rooms r where event_id = %s and kind = %s and not by_hand
             and not exists (select from event_places p where p.room_id = r.id)""",
        (event_id, kind),
    )
    placed = {row["number"]: row["room_id"] for row in _places(conn, event_id, kind)}
    left = [child for number, child in children.items() if number not in placed]
    kept: list[Row] = [
        {**room, "members": [children[number] for number, room_id in placed.items() if room_id == room["id"]]}
        for room in _rooms(conn, event_id, kind)
    ]
    if kind == "team":
        _mix(conn, event_id, kept, left, size)
    else:
        for gender in ("남", "여") if asks_gender else (None,):
            same = [child for child in left if not asks_gender or child["gender"] == gender]
            _by_grade(conn, event_id, [room for room in kept if _gender(room) == gender or not _gender(room)], same, size, gender)


def _gender(room: Row) -> str | None:
    """방의 성별. 정하지 않은 방은 먼저 들어간 아이를 따른다."""
    return room["gender"] or next((child["gender"] for child in room["members"] if child["gender"]), None)


def _order(child: Row) -> tuple[int, str, int]:
    return child["grade"] or 0, child["child_name"] or "", child["number"]


def _by_grade(conn: Conn, event_id: int, rooms: list[Row], children: list[Row], size: int, gender: str | None) -> None:
    left = sorted(children, key=_order)
    for room in rooms:
        if not left:
            return
        grades = [child["grade"] or 0 for child in room["members"]] or [left[0]["grade"] or 0]
        middle = sum(grades) / len(grades)
        near = sorted(left, key=lambda child: abs((child["grade"] or 0) - middle))[: max(size - len(room["members"]), 0)]
        for child in near:
            _put(conn, "room", child["number"], room["id"], False)
            room["members"].append(child)
            left.remove(child)
    new = -(-len(left) // size)
    for index in range(new):  # 마지막 방에 한 명만 남지 않도록 고르게 나눈다.
        room_id = _add(conn, event_id, "room", _next_name(conn, event_id, "room"), gender, False)
        for child in left[len(left) * index // new : len(left) * (index + 1) // new]:
            _put(conn, "room", child["number"], room_id, False)


def _mix(conn: Conn, event_id: int, teams: list[Row], children: list[Row], size: int) -> None:
    total = len(children) + sum(len(team["members"]) for team in teams)
    while len(teams) * size < total:
        team_id = _add(conn, event_id, "team", _next_name(conn, event_id, "team"), None, False)
        teams.append({"id": team_id, "members": []})
    for child in sorted(children, key=lambda child: (child["gender"] or "", *_order(child))):
        same = (child["grade"], child["gender"])
        open_teams = [team for team in teams if len(team["members"]) < size] or teams
        team = min(
            open_teams,
            key=lambda team: (
                len(team["members"]), sum((other["grade"], other["gender"]) == same for other in team["members"]), team["id"],
            ),
        )
        _put(conn, "team", child["number"], team["id"], False)
        team["members"].append(child)


def _next_name(conn: Conn, event_id: int, kind: Kind) -> str:
    used = {room["name"] for room in _rooms(conn, event_id, kind)}
    word = "번 방" if kind == "room" else "조"
    return next(name for number in range(1, 10_000) if (name := f"{number}{word}") not in used)


def _rooms(conn: Conn, event_id: int, kind: Kind) -> list[Row]:
    return conn.execute(
        "select id, name, gender, by_hand from event_rooms where event_id = %s and kind = %s order by id", (event_id, kind)
    ).fetchall()


def _places(conn: Conn, event_id: int, kind: Kind) -> list[Row]:
    return conn.execute(
        """select p.number, p.room_id, p.by_hand from event_places p join orders o using (number) join offers f on f.id = o.offer_id
           where f.event_id = %s and p.kind = %s order by p.number""",
        (event_id, kind),
    ).fetchall()


def _add(conn: Conn, event_id: int, kind: Kind, name: str, gender: str | None, by_hand: bool) -> int:
    row = conn.execute(
        "insert into event_rooms (event_id, kind, name, gender, by_hand) values (%s, %s, %s, %s, %s) returning id",
        (event_id, kind, name, gender, by_hand),
    ).fetchone()
    assert row is not None
    return int(row["id"])


def _put(conn: Conn, kind: Kind, number: int, room_id: int | None, by_hand: bool) -> None:
    conn.execute(
        """insert into event_places (kind, number, room_id, by_hand) values (%s, %s, %s, %s)
           on conflict (kind, number) do update set room_id = excluded.room_id, by_hand = excluded.by_hand""",
        (kind, number, room_id, by_hand),
    )


# 사람이 고치는 일


def keep_size(conn: Conn, event_id: int, kind: Kind, size: int) -> None:
    column = "room_size" if kind == "room" else "team_size"
    conn.execute(f"update event_forms set {column} = %s where offer_id = %s", (size, signups.with_form(conn, event_id)["offer_id"]))


def view(conn: Conn, event_id: int, kind: Kind) -> dict[str, Any]:
    form = signups.with_form(conn, event_id)
    asks_gender = "gender" in form["asks"]
    children = {child["number"]: child for child in signups.live(conn, event_id)}
    places = {row["number"]: row for row in _places(conn, event_id, kind)}

    def people(room_id: int | None) -> list[dict[str, Any]]:
        inside = [child for number, child in children.items() if (places[number]["room_id"] if number in places else None) == room_id]
        return [
            {
                **{name: child[name] for name in ("number", "child_name", "grade", "gender", "class_name")},
                "by_hand": child["number"] in places and places[child["number"]]["by_hand"],
            }
            for child in sorted(inside, key=_order)
        ]

    rooms = [{**room, "people": people(room["id"])} for room in _rooms(conn, event_id, kind)]
    for room in rooms:
        genders = {child["gender"] for child in room["people"]} | {room["gender"]}
        room["mixed"] = kind == "room" and len(genders - {None}) > 1
    return {
        "notice": NO_GENDER if kind == "room" and not asks_gender else None, "size": form["room_size" if kind == "room" else "team_size"],
        "rooms": rooms, "unplaced": people(None),
    }


def add(conn: Conn, event_id: int, kind: Kind, name: str, gender: str | None) -> None:
    signups.with_form(conn, event_id)
    _add(conn, event_id, kind, name, gender, True)


def change(conn: Conn, event_id: int, room_id: int, name: str, gender: str | None) -> None:
    done = conn.execute(
        "update event_rooms set name = %s, gender = %s, by_hand = true where id = %s and event_id = %s", (name, gender, room_id, event_id)
    )
    if done.rowcount == 0:
        raise Refused("방이나 조를 찾을 수 없습니다.")


def remove(conn: Conn, event_id: int, room_id: int) -> None:
    conn.execute("delete from event_rooms where id = %s and event_id = %s", (room_id, event_id))


def move(conn: Conn, event_id: int, kind: Kind, number: int, room_id: int | None, by_hand: bool = True) -> None:
    """room_id가 None이면 배정에서 뺀다. 다시 만들어도 빠진 채로 둔다. by_hand가 false이면 사람이 정하기 전의 상태로 되돌린다."""
    signups.in_event(conn, event_id, number)
    if room_id is not None and room_id not in {room["id"] for room in _rooms(conn, event_id, kind)}:
        raise Refused("방이나 조를 찾을 수 없습니다.")
    if room_id is None and not by_hand:
        conn.execute("delete from event_places where kind = %s and number = %s", (kind, number))
    else:
        _put(conn, kind, number, room_id, by_hand)
