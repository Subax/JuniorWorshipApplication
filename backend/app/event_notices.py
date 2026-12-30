"""행사 공지. 행사마다 문구 묶음을 사람이 한 번 승인하면 정해진 때에 보낼 편지함으로 들어간다.

- 승인하기 전에는 아무것도 만들지 않는다. 문구나 일정을 고치면 승인이 사라지고, 아직 보내지 않은 안내도 거둔다.
- 발송 여부는 편지함이 보내기 직전에 신청의 상태로 다시 확인한다(letters.RECEIVERS).
- 알림톡에는 아이 이름 대신 신청 번호를 적는다. 단톡방용 글에는 신청 번호도 없다.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any, Literal

from psycopg.types.json import Jsonb
from pydantic import StringConstraints

from app import letters, orders, preferences
from app.auth import Teacher
from app.config import Church
from app.db import Conn, Row
from app.forms import Form, Refused
from app.privacy import refuse_names
from app.sources import KST

LAST_HOUR = 21
"""정해진 시각에 보내는 안내는 밤 9시 이후에 새로 만들지 않는다."""

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class NoticesForm(Form):
    """때마다 담당자가 쓰는 문구. 알림톡의 #{안내} 자리에 들어간다."""

    received: Text = "입금이 확인되면 참가가 확정됩니다."
    paid: Text = "준비물과 모이는 시간은 행사 일주일 전에 다시 안내해 드립니다."
    unpaid: Text = "마감일까지 입금해 주시면 참가가 확정됩니다. 이미 입금하셨다면 담당 선생님께 알려 주세요."
    week: Text = "행사가 일주일 앞으로 다가왔습니다. 건강 상태나 일정이 바뀌면 담당 선생님께 알려 주세요."
    eve: Text = "내일 만나요. 오늘은 일찍 쉬게 해 주세요."
    after: Text = "함께해 주셔서 감사합니다. 사진은 담당 선생님이 앨범 링크로 보내 드립니다. 좋았던 점이나 의견을 한 줄로 알려 주세요."
    seat: Text = "신청할 때 저장한 신청 확인 주소를 열어 수락해 주세요. 기한이 지나면 다음 가정에 안내합니다."


Moment = Literal["received", "paid", "unpaid", "week", "eve", "after", "seat"]


@dataclass(frozen=True)
class _Plan:
    name: str
    template: str
    receivers: str


PLANS: dict[Moment, _Plan] = {
    "received": _Plan("신청 직후", "event_received", "신청한 보호자"),
    "paid": _Plan("입금 확인 직후", "event_paid", "입금한 보호자"),
    "unpaid": _Plan("마감 3일 전", "event_unpaid", "입금 전인 보호자"),
    "week": _Plan("행사 7일 전", "event_soon", "확정된 보호자"),
    "eve": _Plan("행사 전날", "event_soon", "확정된 보호자"),
    "after": _Plan("행사 후", "event_after", "확정된 보호자"),
    "seat": _Plan("빈자리가 생겼을 때", "event_seat", "대기 순서가 된 보호자"),
}


def _window(moment: Moment, event: Row, today: date) -> tuple[date, date]:
    """이 기간에만 안내를 새로 만든다. 맥미니가 잠시 꺼져 있었어도 늦지 않은 안내는 나간다."""
    starts_on, ends_on, closes_on = event["starts_on"], event["ends_on"], event["closes_on"]
    return {
        "received": (date.min, starts_on - timedelta(days=1)),
        "paid": (date.min, ends_on),
        "unpaid": (closes_on - timedelta(days=3), closes_on),
        "week": (starts_on - timedelta(days=7), starts_on - timedelta(days=2)),
        "eve": (starts_on - timedelta(days=1), starts_on - timedelta(days=1)),
        "after": (ends_on + timedelta(days=1), ends_on + timedelta(days=7)),
        "seat": (date.min, starts_on),
    }[moment]


def _events(conn: Conn, offer_id: int | None = None) -> list[Row]:
    return conn.execute(
        """select e.*, o.name, o.price, o.closes_on, f.notices, f.approved_by, f.approved_at
           from shown_events e join offers o on o.id = e.offer_id join event_forms f on f.offer_id = e.offer_id join events v on v.id = e.event_id
           where case when %(offer)s::bigint is null
                        then f.approved_at is not null and o.forgotten_at is null and not 'notices' = any(v.off_steps)
                      else o.id = %(offer)s end order by o.id""",
        {"offer": offer_id},
    ).fetchall()


# 문구와 승인


def texts(event: Row) -> dict[str, str]:
    return NoticesForm.model_validate(event["notices"]).model_dump()


def save(conn: Conn, offer_id: int, form: NoticesForm) -> str | None:
    """이름일 수 있는 낱말이 있으면 안내 문구를 돌려준다."""
    orders.hold(conn)
    warning = refuse_names(conn, *form.model_dump().values())
    [event] = _events(conn, offer_id)
    if form.model_dump() != texts(event):
        conn.execute("update event_forms set notices = %s where offer_id = %s", (Jsonb(form.model_dump()), offer_id))
        unapprove(conn, offer_id)
    return warning


def approve(conn: Conn, offer_id: int, seen: NoticesForm, me: Teacher) -> None:
    """seen은 승인하는 사람이 화면에서 본 문구. 그 사이 다른 사람이 고쳤으면 승인하지 않는다."""
    orders.hold(conn)
    [event] = _events(conn, offer_id)
    if seen.model_dump() != texts(event):
        raise Refused("그사이 문구가 바뀌었습니다. 화면을 새로 열어 확인해 주세요.")
    if not (event["gathering"] and event["supplies"]):
        raise Refused("모이는 시간과 장소, 준비물을 신청 양식에 먼저 입력해 주세요.")
    conn.execute(
        "update event_forms set notices = %s, approved_by = %s, approved_at = now() where offer_id = %s",
        (Jsonb(texts(event)), me.id, offer_id),
    )


def unapprove(conn: Conn, offer_id: int) -> None:
    conn.execute("update event_forms set approved_by = null, approved_at = null where offer_id = %s", (offer_id,))
    withdraw(conn, offer_id)


def withdraw(conn: Conn, offer_id: int) -> None:
    """아직 보내지 않은 안내를 거둔다. 승인과 단계가 그대로이면 때에 맞춰 다시 만든다."""
    conn.execute(
        """delete from letters l using orders o where o.number = l.order_number and o.offer_id = %s
             and l.state in ('draft', 'waiting', 'failed')""",
        (offer_id,),
    )


def unapproved(conn: Conn) -> list[Row]:
    """신청을 받기 시작했지만 문구를 승인하지 않아 안내가 나가지 않는 행사."""
    return conn.execute(
        """select e.event_id as id, o.name from event_forms f join offer_states o on o.id = f.offer_id join shown_events e using (offer_id)
                join events v on v.id = e.event_id
           where f.approved_at is null and o.state <> 'draft' and e.ends_on >= current_date and not 'notices' = any(v.off_steps)
           order by e.event_id"""
    ).fetchall()


def listed(conn: Conn, offer_id: int, church: Church) -> list[dict[str, Any]]:
    [event] = _events(conn, offer_id)
    written = texts(event)
    found = []
    for moment, plan in PLANS.items():
        first = _window(moment, event, date.min)[0]
        sample = {"number": "(번호)", "amount": event["price"], "offered_until": None}
        variables = _variables(church, plan.template, sample, event, written[moment])
        found.append({
            "moment": moment, "name": plan.name, "receivers": plan.receivers,
            "sends_on": first if first > date.min else None,
            "text": written[moment],
            "preview": letters.filled(church.alerts, plan.template, variables),
            "group_text": _group_text(church, event, moment, written[moment]),
        })
    return found


def _group_text(church: Church, event: Row, moment: Moment, text: str) -> str | None:
    """단톡방에 사람이 직접 올리는 글. 한 가정에만 보내는 안내에는 없다."""
    if moment in ("received", "paid", "seat"):
        return None
    lines = [f"[{church.ministry}] {event['name']}", f"날짜: {_days(event)}"]
    if moment == "unpaid":
        lines.append(f"신청과 입금 마감: {_day(event['closes_on'])}")
    if moment in ("week", "eve"):
        lines += [f"모임: {event['gathering']}", f"준비물: {event['supplies']}"]
    return "\n".join([*lines, text])


# 발송


def schedule(conn: Conn, church: Church, now: datetime) -> None:
    """때가 된 안내를 보낼 편지함에 넣는다. 같은 안내는 한 번만 만든다. orders.hold()를 먼저 부른다."""
    today = now.astimezone(KST).date()
    daytime = church.alerts.hour <= now.astimezone(KST).hour < LAST_HOUR
    for event in _events(conn):
        written = texts(event)
        for moment, plan in PLANS.items():
            if not church.alerts.templates.get(plan.template):
                continue
            first, last = _window(moment, event, today)
            if not first <= today <= last or (moment not in ("received", "paid") and not daytime):
                continue
            for order in conn.execute(orders.ORDERS + "where o.offer_id = %s order by o.number", (event["offer_id"],)).fetchall():
                if order["state"] not in letters.RECEIVERS[plan.template]:
                    continue
                if moment == "unpaid" and order["paid_amount"] > 0:
                    continue  # 일부 입금한 가정에는 선생님이 남은 금액을 따로 알린다.
                if moment == "unpaid" and order["ordered_at"] >= datetime.combine(first, time(church.alerts.hour), KST):
                    continue  # 마감 직전에 신청한 가정은 신청 확인에서 이미 안내받았다.
                letters.add_once(
                    conn, _key(moment, order), order["number"], plan.template, _variables(church, plan.template, order, event, written[moment]),
                    event["approved_by"], church.orders.auto_send, now,
                )


def _key(moment: Moment, order: Row) -> str:
    """기한을 새로 정해 자리를 다시 안내하면 다른 안내로 본다."""
    until = order["offered_until"]
    return f"event:{moment}:{order['number']}" + (f":{until.isoformat()}" if until else "")


def told(conn: Conn, rows: list[Row]) -> dict[int, bool]:
    """답을 기다리는 가정마다 지금 기한의 자리 안내를 실제로 보냈는지."""
    keys = {row["number"]: _key("seat", row) for row in rows if row["state"] == "offered"}
    sent = {row["key"] for row in conn.execute("select key from letters where state = 'sent' and key = any(%s)", (list(keys.values()),))}
    return {number: key in sent for number, key in keys.items()}


def _variables(church: Church, template: str, order: Row, event: Row, text: str) -> dict[str, str]:
    account, until = church.orders, order["offered_until"]
    values = {
        "교회": church.name, "신청": event["name"], "번호": str(order["number"]), "금액": f"{order['amount']:,}",
        "계좌": f"{account.bank} {account.number} {account.holder}", "마감일": _day(event["closes_on"]), "날짜": _days(event),
        "모임": event["gathering"], "준비물": event["supplies"],
        "기한": f"{_day(until.astimezone(KST).date())} {until.astimezone(KST).hour}시" if until else "안내한 다음 날 21시",
        "안내": text,
    }
    return {name: values[name] for name in preferences.ALERT_VARIABLES[template]}


def _day(day: date) -> str:
    return f"{day.month}월 {day.day}일"


def _days(event: Row) -> str:
    if event["starts_on"] == event["ends_on"]:
        return _day(event["starts_on"])
    return f"{_day(event['starts_on'])}부터 {_day(event['ends_on'])}까지"
