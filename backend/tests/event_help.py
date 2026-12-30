"""행사 신청 시험의 공통 준비. 이름과 번호는 모두 가상이다."""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from app import event_notices, intake, preferences
from app.alerts import Sender
from app.deps import now, today
from app.sources import KST
from conftest import World
from order_help import ACCOUNT, Desk

NAMES = ("노을", "바다", "하늘", "이슬", "새벽", "은하", "구름", "나무")
TEMPLATES = ("event_received", "event_paid", "event_unpaid", "event_soon", "event_after", "event_seat")


@dataclass
class Camp(Desk):
    """신청을 받는 중인 가상 캠프. 시작은 30일 뒤, 2박 3일, 신청 마감은 20일 뒤."""

    event: int = 0
    body: dict[str, Any] = field(default_factory=dict)

    @property
    def path(self) -> str:
        return f"/api/events/{self.event}"

    def meals(self) -> list[int]:
        return [meal["id"] for meal in self.admin.get(f"{self.path}/signup").json()["meals"]]

    def apply(self, name: str = "가상 노을", grade: int = 3, **more: Any) -> dict[str, Any]:
        answers = {"gender": "남", "bus": True, "meals": self.meals()} if "gender" in self.body["asks"] else {"meals": self.meals()}
        return self.order(name, grade, **{**answers, **more})

    def order(self, name: str = "가상 노을", grade: int = 3, quantity: int = 1, **more: Any) -> dict[str, Any]:
        self.outside = self.world.guardian()  # 같은 주소의 횟수 제한에 걸리지 않게 한다.
        return super().order(name, grade, quantity, **more)

    def save(self, **changes: Any) -> Any:
        meals = self.admin.get(f"{self.path}/signup").json()["meals"]
        return self.admin.put(f"{self.path}/signup", json={**self.body, "meals": meals, **changes})

    def board(self) -> dict[str, Any]:
        return dict(self.admin.get(f"{self.path}/applications").json())

    def states(self) -> dict[int, str]:
        return {row["number"]: row["state"] for row in self.board()["applications"]}

    def mine(self, order: dict[str, Any]) -> dict[str, Any]:
        return dict(self.outside.get(f"/api/my-order/{order['receipt']}").json())

    def approve(self) -> None:
        found = self.admin.get(f"{self.path}/notices").json()["notices"]
        answer = self.admin.post(f"{self.path}/notices/approve", json={each["moment"]: each["text"] for each in found})
        assert answer.status_code == 200, answer.text

    def shift(self, days: int) -> None:
        """행사의 모든 날짜를 옮긴다. 시간이 흐른 것과 같다."""
        with self.world.pool.connection() as conn:
            conn.execute(
                "update events set held_on = held_on + %(d)s, ends_on = ends_on + %(d)s where id = %(id)s", {"d": days, "id": self.event}
            )
            conn.execute("update offers set closes_on = closes_on + %s where event_id = %s", (days, self.event))
            conn.execute("update event_meals set day = day + %s where event_id = %s", (days, self.event))

    def at(self, days: int, hour: int = 11) -> datetime:
        """오늘부터 며칠 뒤의 시각."""
        return datetime.combine(today() + timedelta(days=days), datetime.min.time(), KST) + timedelta(hours=hour)

    def letters(self) -> list[tuple[str, str]]:
        return [(row["template"], row["state"]) for row in self.admin.get("/api/orders/letters").json()]

    def send_all(self, sender: Sender, at: datetime | None = None) -> None:
        """안내를 만들고, 취소할 수 있는 10초가 지난 뒤 보낸다."""
        at = at or now()
        self.fill_box(at)
        with self.world.pool.connection() as conn:
            conn.execute("update letters set send_after = %s where state = 'waiting'", (at - timedelta(minutes=1),))
        self.round(sender, at)

    def fill_box(self, at: datetime) -> None:
        """접수함을 옮기고 그 시각의 안내를 편지함에 넣기만 한다."""
        with self.world.pool.connection() as conn:
            church = preferences.current(conn, self.world.settings.church)
            intake.collect(conn, church)
            event_notices.schedule(conn, church, at)


def open_camp(world: World, **changes: Any) -> Camp:
    world.settings = replace(world.settings, public_url="https://album.church.test")
    admin = world.client()
    admin.put("/api/settings/modules", json={"on": ["events"]})
    admin.put("/api/settings/orders", json=ACCOUNT)
    for name in TEMPLATES:
        admin.post(f"/api/settings/alerts/{name}/approve", json={"template_id": f"KA-{name}"})
    start = today() + timedelta(days=30)
    event = admin.post("/api/events", json={"name": "가상 겨울캠프", "held_on": str(start)}).json()["id"]
    days = [str(start + timedelta(days=number)) for number in range(3)]
    body = {
        "ends_on": days[2], "place": "가상 수련원", "price": 50_000, "closes_on": str(today() + timedelta(days=20)), "note": "가상 안내",
        "capacity": None, "asks": ["gender", "bus", "allergies", "medicine"],
        "meals": [{"day": day, "name": name} for day, name in ((days[0], "점심"), (days[0], "저녁"), (days[1], "아침"), (days[1], "점심"), (days[2], "아침"))],
        "meals_lock_at": None, "gathering": "아침 9시 교회 앞", "supplies": "세면도구와 겉옷", **changes,
    }
    saved = admin.put(f"/api/events/{event}/signup", json=body)
    assert saved.status_code == 200, saved.text
    shared = admin.post(f"/api/events/{event}/signup/open")
    assert shared.status_code == 200, shared.text
    token = shared.json()["share"]["url"].rsplit("/", 1)[1]
    return Camp(world, admin, world.guardian(), saved.json()["offer_id"], token, event, body)
