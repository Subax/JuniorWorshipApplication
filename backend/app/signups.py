"""행사의 신청 양식과 신청한 아이의 답. 접수, 입금, 편지함은 orders, intake, deposits, letters를 함께 쓴다.

- 이름과 연락처는 personal.order_people, 성별과 차량과 건강 정보는 personal.event_answers에만 있다.
- 건강 정보(알레르기, 약)는 보호자가 별도로 동의했을 때만 받는다. 동의하지 않아도 신청할 수 있다.
"""

from datetime import date, datetime, time
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from app import event_notices, letters, orders, seats
from app.auth import Teacher
from app.config import Short
from app.db import Conn, Row
from app.deps import now
from app.forms import BadValue, Form, Refused
from app.sources import KST

Ask = Literal["gender", "bus", "allergies", "medicine"]
Gender = Literal["남", "여"]
ASKS: dict[Ask, str] = {"gender": "성별", "bus": "차량 이용", "allergies": "알레르기", "medicine": "복용하는 약"}
HEALTH = ("allergies", "medicine")
# 식품의 표시 기준에 자주 나오는 알레르기 재료. 목록에 없는 것은 직접 적는다.
ALLERGIES = (
    "달걀", "우유", "땅콩", "호두", "잣", "대두", "밀", "메밀", "새우", "게", "오징어", "조개류", "고등어", "닭고기", "돼지고기", "쇠고기",
    "복숭아", "토마토", "아황산류",
)
LIVE = ("waiting", "paid", "received")
"""자리가 정해진 신청. 식사 인원, 방 배정, 당일 확인은 이 신청만 센다."""

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Item = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]


class Answers(Form):
    """보호자의 답 중 행사에만 있는 것."""

    meals: Annotated[list[int], Field(max_length=60)] = []
    gender: Gender | None = None
    bus: bool | None = None
    allergies: Annotated[list[Item], Field(max_length=20)] | None = None
    """빈 목록은 '없음', None은 답하지 않음."""
    medicine: Text | None = None
    health_agreed: bool = False


class MealBody(Form):
    id: int | None = None
    day: date
    name: Short


class SignupBody(Form):
    ends_on: date
    place: Text = ""
    price: Annotated[int, Field(ge=0, le=1_000_000)]
    """0이면 입금 없이 바로 참가가 확정된다."""
    closes_on: date
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    capacity: Annotated[int, Field(ge=1, le=1000)] | None = None
    asks: list[Ask] = []
    meals: Annotated[list[MealBody], Field(max_length=60)] = []
    meals_lock_at: datetime | None = None
    gathering: Text = ""
    """모이는 시간과 장소."""
    supplies: Text = ""
    """준비물."""

    @field_validator("meals_lock_at")
    @classmethod
    def korean_time(cls, at: datetime | None) -> datetime | None:
        return at.replace(tzinfo=KST) if at and at.tzinfo is None else at

    @model_validator(mode="after")
    def meals_differ(self) -> "SignupBody":
        if len({(meal.day, meal.name) for meal in self.meals}) != len(self.meals):
            raise ValueError("같은 날에 이름이 같은 식사가 있습니다.")
        return self


# 양식


def event(conn: Conn, event_id: int) -> Row:
    """신청 양식을 아직 만들지 않았으면 offer_id가 None이다."""
    row = conn.execute(
        """select e.id, e.name, e.held_on as starts_on, coalesce(e.ends_on, e.held_on) as ends_on, e.place, e.off_steps, o.id as offer_id,
                  o.price, o.closes_on, o.note, o.state, o.token, o.forgotten_at, f.capacity, f.asks, f.meals_lock_at, f.gathering,
                  f.supplies, f.notices, f.approved_by, f.approved_at, f.room_size, f.team_size
           from events e left join offer_states o on o.event_id = e.id left join event_forms f on f.offer_id = o.id where e.id = %s""",
        (event_id,),
    ).fetchone()
    if row is None:
        raise Refused("행사를 찾을 수 없습니다. 목록을 새로 열어 주세요.")
    return row


def with_form(conn: Conn, event_id: int) -> Row:
    found = event(conn, event_id)
    if found["offer_id"] is None:
        raise Refused("신청 양식을 먼저 저장해 주세요.")
    return found


def meals(conn: Conn, event_id: int) -> list[Row]:
    """식사 인원을 끈 행사이면 비어 있다."""
    return conn.execute(
        "select id, day, name from shown_meals where event_id = %s order by day, position, id", (event_id,)
    ).fetchall()


def save(conn: Conn, event_id: int, body: SignupBody, me: Teacher) -> None:
    orders.hold(conn)
    before = event(conn, event_id)
    served = "meals" not in before["off_steps"]
    if not served:
        body = body.model_copy(update={"meals": [], "meals_lock_at": None})
    _check_dates(before["starts_on"], body)
    conn.execute("update events set ends_on = %s, place = %s where id = %s", (body.ends_on, body.place, event_id))
    offer_id = before["offer_id"]
    if offer_id is None:
        offer_id = orders.add_offer(conn, before["name"], body.price, body.closes_on, body.note, me, event_id)
        conn.execute("insert into event_forms (offer_id) values (%s)", (offer_id,))
    else:
        orders.change_offer(conn, offer_id, before["name"], body.price, body.closes_on, body.note)
        if any(getattr(body, name) != before[name] for name in ("ends_on", "price", "closes_on", "gathering", "supplies")):
            event_notices.unapprove(conn, offer_id)
    conn.execute(
        "update event_forms set capacity = %s, asks = %s, gathering = %s, supplies = %s where offer_id = %s",
        (body.capacity, list(dict.fromkeys(body.asks)), body.gathering, body.supplies, offer_id),
    )
    if not served:
        return  # 숨긴 식사와 식사 인원 마감은 저장한 그대로 둔다.
    conn.execute("update event_forms set meals_lock_at = %s where offer_id = %s", (body.meals_lock_at, offer_id))
    if body.meals_lock_at is None or body.meals_lock_at > now():
        conn.execute("update event_meals set fixed = null where event_id = %s", (event_id,))
    _save_meals(conn, event_id, body.meals)


def _check_dates(starts_on: date, body: SignupBody) -> None:
    if body.ends_on < starts_on:
        raise BadValue("끝나는 날은 시작하는 날보다 빠를 수 없습니다.")
    if body.closes_on > starts_on:
        raise BadValue("신청 마감일은 행사 시작일보다 늦을 수 없습니다.")
    if any(not starts_on <= meal.day <= body.ends_on for meal in body.meals):
        raise BadValue("식사 날짜는 행사 기간 안에서 선택해 주세요.")
    if body.meals_lock_at and body.meals_lock_at > datetime.combine(body.ends_on, time.max, KST):
        raise BadValue("식사 인원 마감은 행사가 끝나기 전이어야 합니다.")


def _save_meals(conn: Conn, event_id: int, wanted: list[MealBody]) -> None:
    known = {meal["id"] for meal in meals(conn, event_id)}
    kept = {meal.id for meal in wanted if meal.id is not None}
    if kept - known:
        raise BadValue("식사를 찾을 수 없습니다. 화면을 새로 열어 주세요.")
    gone = list(known - kept)
    used = conn.execute(
        """select 1 from order_status s join offers o on o.id = s.offer_id
             where o.event_id = %(event)s and s.state <> 'cancelled' and s.meals && %(gone)s::bigint[]
           union all select 1 from event_teachers where event_id = %(event)s and meals && %(gone)s::bigint[] limit 1""",
        {"event": event_id, "gone": gone},
    ).fetchone()
    if used:
        raise Refused("이미 신청한 사람이 있는 식사는 삭제할 수 없습니다.")
    conn.execute("delete from event_meals where id = any(%s)", (gone,))
    for position, meal in enumerate(wanted):
        if meal.id is None:
            conn.execute(
                "insert into event_meals (event_id, day, name, position) values (%s, %s, %s, %s)", (event_id, meal.day, meal.name, position)
            )
        else:
            conn.execute(
                "update event_meals set day = %s, name = %s, position = %s where id = %s", (meal.day, meal.name, position, meal.id)
            )


# 보호자의 답


def has_form(conn: Conn, offer: Row) -> bool:
    """행사이면 신청 양식까지 저장했는지. 양식이 없는 행사의 링크는 열지 않는다."""
    return offer["kind"] != "event" or conn.execute("select 1 from shown_events where offer_id = %s", (offer["id"],)).fetchone() is not None


def shown(conn: Conn, offer_id: int) -> Row:
    """외부 신청 화면이 보는 행사 정보. 그 서버의 권한으로 읽는다."""
    found = conn.execute("select * from shown_events where offer_id = %s", (offer_id,)).fetchone()
    assert found is not None
    return {**found, "meals": meals(conn, found["event_id"])}


def check(form: Row, answers: Answers) -> None:
    """양식에서 묻는 것만, 물은 것은 빠짐없이."""
    if not set(answers.meals) <= {meal["id"] for meal in form["meals"]}:
        raise BadValue("식사를 다시 선택해 주세요.")
    for ask, name in ASKS.items():
        value = getattr(answers, ask)
        if ask not in form["asks"]:
            if value is not None:
                raise BadValue(f"이 행사에서는 {name}을(를) 받지 않습니다.")
        elif ask in HEALTH:
            if value is not None and not answers.health_agreed:
                raise BadValue("알레르기와 약은 건강 정보 동의를 선택한 뒤에 입력해 주세요.")
            if value is None and answers.health_agreed:
                raise BadValue(f"{name}을(를) 입력해 주세요. 없으면 '없음'을 선택해 주세요.")
        elif value is None:
            raise BadValue(f"{name}을(를) 선택해 주세요.")


def keep_answers(conn: Conn, received: Row) -> None:
    """접수함에서 옮긴 신청 한 줄의 답."""
    conn.execute(
        """insert into personal.event_answers (number, gender, bus, allergies, medicine, health_agreed_at)
           values (%(number)s, %(gender)s, %(bus)s, %(allergies)s, %(medicine)s,
                   case when %(health_agreed)s then %(received_at)s::timestamptz end)""",
        received,
    )


# 신청 명단


def applications(conn: Conn, found: Row) -> list[Row]:
    answers = {
        row["number"]: row
        for row in conn.execute(
            """select a.number, a.gender, a.bus, a.allergies, a.medicine, a.health_agreed_at is not null as health_agreed
               from personal.event_answers a join orders o using (number) where o.offer_id = %s""",
            (found["offer_id"],),
        )
    }
    rows = orders.orders(conn, found["offer_id"])
    waiting = sorted((row for row in rows if row["state"] == "queued"), key=lambda row: (row["queued_at"], row["number"]))
    places = {row["number"]: place for place, row in enumerate(waiting, start=1)}
    blank = dict.fromkeys(("gender", "bus", "allergies", "medicine", "health_agreed"))
    for row in rows:
        row |= {name: value for name, value in answers.get(row["number"], blank).items() if name != "number"}
        row["waiting_number"] = places.get(row["number"])
        # 기한 안에 답하지 않아 취소된 신청. 보호자가 취소한 것과 구분한다.
        row["missed"] = row["state"] == "cancelled" and bool(row["offered_until"] and row["cancelled_at"] > row["offered_until"])
    return rows


def live(conn: Conn, event_id: int) -> list[Row]:
    """자리가 정해진 아이. 신청 양식이 없는 행사이면 비어 있다."""
    found = event(conn, event_id)
    return [row for row in applications(conn, found) if row["state"] in LIVE] if found["offer_id"] else []


def counts(rows: list[Row], capacity: int | None) -> dict[str, Any]:
    by_state = {state: sum(row["state"] == state for row in rows) for state in (*LIVE, "offered", "queued", "cancelled")}
    taken = sum(by_state[state] for state in (*LIVE, "offered"))
    return {**by_state, "taken": taken, "capacity": capacity}


def in_event(conn: Conn, event_id: int, number: int) -> Row:
    row = conn.execute(orders.ORDERS + "where o.number = %s and f.event_id = %s", (number, event_id)).fetchone()
    if row is None:
        raise Refused("신청을 찾을 수 없습니다.")
    return row


def change_meals(conn: Conn, event_id: int, number: int, wanted: list[int]) -> None:
    """선생님이 보호자의 연락을 받아 고친다. 식사 인원 마감 뒤에도 가능하고 바뀐 식사로 표시된다."""
    if in_event(conn, event_id, number)["state"] == "cancelled":
        raise Refused("취소된 신청입니다.")
    conn.execute("update orders set meals = %s where number = %s", (known_meals(conn, event_id, wanted), number))


def known_meals(conn: Conn, event_id: int, wanted: list[int]) -> list[int]:
    if not set(wanted) <= {meal["id"] for meal in meals(conn, event_id)}:
        raise BadValue("식사를 다시 선택해 주세요.")
    return sorted(set(wanted))


def accept(conn: Conn, event_id: int, number: int) -> None:
    """전화로 답한 가정을 대신해 수락한다."""
    orders.hold(conn)
    in_event(conn, event_id, number)
    if not seats.accept(conn, number, now()):
        raise Refused("자리 안내를 받은 신청만 수락할 수 있습니다.")
    letters.drop(conn, number)

