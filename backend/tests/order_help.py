"""신청과 입금 시험의 공통 준비. 이름과 번호는 모두 가상이다."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from app import order_rounds
from app.alerts import Sender
from app.deps import now, today
from conftest import World

ACCOUNT = {"bank": "가상은행", "number": "000-00-000000", "holder": "가상교회", "keep_days": 90, "auto_send": True}


@dataclass
class Desk:
    """신청 한 건을 받는 중인 교회."""

    world: World
    admin: TestClient
    outside: TestClient
    offer: int
    token: str

    def order(self, name: str = "가상 노을", grade: int = 3, quantity: int = 1, **more: Any) -> dict[str, Any]:
        form = self.outside.get(f"/api/order-form/{self.token}").json()
        answer = self.send(form["receipt"], child_name=name, grade=grade, quantity=quantity, **more)
        assert answer.status_code == 201, answer.text
        return dict(answer.json())

    def send(self, receipt: str, **values: Any) -> Any:
        body = {"child_name": "가상 노을", "grade": 3, "phone": "010-0000-0001", "quantity": 1, "agreed": True, "guardian": True}
        return self.outside.post(f"/api/order-form/{self.token}", json={**body, "receipt": receipt, **values})

    def round(self, sender: Sender | None = None, at: datetime | None = None) -> None:
        order_rounds.run(self.world.pool, sender, self.world.settings.church, at or now())

    def show(self) -> dict[str, Any]:
        return dict(self.admin.get(f"/api/orders/offers/{self.offer}").json())

    def states(self) -> dict[int, str]:
        return {row["number"]: row["state"] for row in self.show()["orders"]}

    def phone(self) -> dict[str, str]:
        """연결한 휴대폰이 보내는 머리글."""
        code = self.admin.post("/api/orders/phones", json={"name": "가상 휴대폰"}).json()["code"]
        key = self.outside.post("/api/bank/link", json={"code": code}).json()["key"]
        return {"Authorization": f"Bearer {key}"}

    def alert(self, headers: dict[str, str], text: str, at: datetime | None = None, **more: Any) -> str:
        answer = self.outside.post(
            "/api/bank/alerts", json={"text": text, "received_at": (at or now()).isoformat(), **more}, headers=headers
        )
        assert answer.status_code == 200, answer.text
        return str(answer.json()["result"])

    def pay(self, headers: dict[str, str], payer: str, amount: int, at: datetime | None = None) -> None:
        assert self.alert(headers, f"입금 {amount:,}원 {payer} 잔액 9,876,543원", at) == "recorded"

    def deposits(self) -> list[dict[str, Any]]:
        return list(self.admin.get("/api/orders/deposits?everything=true").json())


def open_desk(world: World, price: int = 12_000) -> Desk:
    world.settings = replace(world.settings, public_url="https://album.church.test")
    admin = world.client()
    admin.put("/api/settings/modules", json={"on": ["orders"]})
    admin.put("/api/settings/orders", json=ACCOUNT)
    body = {"name": "가상 QT책 1, 2월호", "price": price, "closes_on": str(today() + timedelta(days=7)), "note": "가상 안내"}
    offer = admin.post("/api/orders/offers", json=body).json()["id"]
    shared = admin.post(f"/api/orders/offers/{offer}/open").json()["share"]
    return Desk(world, admin, world.guardian(), offer, shared["url"].rsplit("/", 1)[1])
