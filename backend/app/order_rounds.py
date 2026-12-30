"""작업 처리기가 몇 초마다 하는 신청과 입금의 일: 접수함 옮기기, 안내 발송, 확인할 일 갱신."""

from datetime import datetime

from psycopg_pool import ConnectionPool

from app import bank_phones, deposits, event_notices, event_reviews, intake, letters, orders, preferences, seats, todos
from app.alerts import Sender
from app.config import Church
from app.db import Conn


def run(pool: ConnectionPool[Conn], sender: Sender | None, base: Church, now: datetime) -> None:
    with pool.connection() as conn:
        church = preferences.current(conn, base)
        intake.collect(conn, church)
        if "events" in church.modules:
            if sender is not None:
                event_notices.schedule(conn, church, now)
            event_reviews.ask(conn, now.date())
    letters.send_due(pool, sender, church.alerts, now)
    with pool.connection() as conn:
        refresh_todos(conn, church, sender is not None)


def refresh_todos(conn: Conn, church: Church, connected: bool) -> None:
    """조건이 있는 동안만 보인다. 모듈을 끄면 모두 사라진다."""
    on, to = bool(church.modules & {"orders", "events"}), intake.receiver(conn)
    open_deposits, troubled = deposits.waiting(conn), letters.troubled(conn)
    todos.keep(
        conn, on and open_deposits > 0, "deposits-open", "입금", f"확인이 필요한 입금이 {open_deposits}건 있습니다", "#/orders/deposits", to
    )
    todos.keep(conn, on and troubled > 0, "letters-stopped", "안내", f"보내지 못한 안내가 {troubled}건 있습니다", "#/orders/letters", to)
    silent = letters.off(church.alerts, connected, orders.taking(conn, church.modules))
    todos.keep(conn, silent is not None, "letters-off", "안내", silent or "", "#/connections", "admin")
    phones = bank_phones.listed(conn)
    conn.execute(
        "delete from todos where key like 'bank-phone:%%' and key <> all(%s)", ([f"bank-phone:{phone['id']}" for phone in phones],)
    )
    for phone in phones:
        title = f"입금 알림 휴대폰 '{phone['name']}'의 연결 점검이 필요합니다. 하루 동안 신호가 없습니다"
        todos.keep(conn, on and bool(phone["silent"]), f"bank-phone:{phone['id']}", "입금", title, "#/orders/phones", to)
    events = "events" in church.modules
    answers, unapproved = seats.offered(conn), event_notices.unapproved(conn)
    todos.keep(
        conn, events and answers > 0, "event-seats", "행사", f"대기하던 가정 {answers}곳이 자리 안내에 답하지 않았습니다", "#/events", to
    )
    todos.keep(
        conn, events and unapproved > 0, "event-notices", "행사", f"공지 문구의 승인이 필요한 행사가 {unapproved}건 있습니다", "#/events", to
    )
    old = orders.expired(conn, church.orders.keep_days)
    todos.keep(
        conn, bool(old), "orders-expired", "신청", f"보관 기한이 지난 신청자 정보가 {len(old)}건 있습니다. 확인 후 삭제해 주세요",
        "#/orders/expired", "admin",
    )
