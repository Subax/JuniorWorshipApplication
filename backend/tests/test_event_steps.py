"""행사마다 고르는 준비 단계와 직접 추가한 단계. 끈 단계는 화면, 할 일, 안내에서 빠지고 자료는 그대로 남는다."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import event_record
from app.deps import now, today
from calendar_help import pasted
from conftest import World
from event_help import Camp, open_camp
from test_alerts import Outbox

ALL = ["signup", "notices", "meals", "rooms", "check", "costs", "review"]
WITH_SIGNUP = ["signup", "notices", "meals", "rooms", "check"]


def shown(client: TestClient, event: int) -> dict[str, Any]:
    return next(each for each in client.get("/api/events").json()["events"] if each["id"] == event)


def choose(camp: Camp, *on: str) -> Any:
    return camp.admin.put(f"{camp.path}/steps", json={"on": on})


def without(*off: str) -> list[str]:
    return [step for step in ALL if step not in off]


def closed_camp(world: World, **changes: Any) -> Camp:
    """신청을 마감한 캠프."""
    camp = open_camp(world, **changes)
    assert camp.admin.post(f"{camp.path}/signup/close").status_code == 200
    return camp


# 고르기


def test_events_made_before_keep_every_step(world: World) -> None:
    admin = world.client()
    with world.pool.connection() as conn:
        row = conn.execute("insert into events (name, held_on) values ('가상 지난 캠프', '2027-01-22') returning id").fetchone()
    assert row is not None
    event = shown(admin, row["id"])
    assert (event["steps"], event["own_steps"]) == (ALL, []) and "off_steps" not in event
    admin.post("/api/events", json={"name": "가상 캠프", "held_on": "2027-02-05"})
    assert [each["steps"] for each in admin.get("/api/events").json()["events"]] == [ALL, ALL]


def test_steps_are_chosen_when_the_event_is_made(world: World) -> None:
    admin = world.client()
    admin.put("/api/settings/modules", json={"on": ["events"]})
    body = {"name": "가상 모임", "held_on": "2027-01-22"}
    for wrong in (["rooms"], ["costs", "notices"], ["없는 단계"]):
        assert admin.post("/api/events", json={**body, "steps": wrong}).status_code == 422
    event = admin.post("/api/events", json={**body, "steps": []}).json()["id"]
    assert shown(admin, event)["steps"] == []
    assert [task["title"] for task in shown(admin, event)["tasks"]] == ["기획서 작성", "준비물 준비"]
    # 결산을 켜면 자동으로 만든 할 일도 나온다. 지웠다가 실행 취소해도 결산의 할 일이다.
    assert admin.put(f"/api/events/{event}/steps", json={"on": ["costs"]}).status_code == 200
    last = shown(admin, event)["tasks"][-1]
    assert (last["title"], last["due_on"]) == ("결산 정리", "2027-01-29")
    admin.delete(f"/api/event-tasks/{last['id']}")
    again = {name: last[name] for name in ("title", "owner_id", "due_on", "done", "step")}
    assert admin.post(f"/api/events/{event}/tasks", json=again).status_code == 201
    admin.put(f"/api/events/{event}/steps", json={"on": []})
    assert [task["title"] for task in shown(admin, event)["tasks"]] == ["기획서 작성", "준비물 준비"]


def test_a_plan_on_the_calendar_starts_with_chosen_steps(world: World) -> None:
    admin = world.client()
    admin.post("/api/calendar/imports/table", json={"text": pasted()})
    plans = [each for each in admin.get("/api/calendar?year=2027").json()["items"] if each["dated"] and each["id"] and not each["event_id"]]
    first, second = plans[0]["id"], plans[1]["id"]
    made = admin.post(f"/api/calendar/plans/{first}/event", json={"steps": ["costs"]}).json()["event_id"]
    assert shown(admin, made)["steps"] == ["costs"]
    assert admin.post(f"/api/calendar/plans/{first}/event", json={"steps": ALL}).json()["event_id"] == made
    assert shown(admin, made)["steps"] == ["costs"]  # 이미 시작한 행사의 단계는 바뀌지 않는다.
    assert admin.post(f"/api/calendar/plans/{second}/event", json={"steps": ["rooms"]}).status_code == 422
    assert shown(admin, admin.post(f"/api/calendar/plans/{second}/event").json()["event_id"])["steps"] == ALL


def test_only_organizers_choose_and_everyone_sees(world: World) -> None:
    camp, helper, pastor = open_camp(world), world.client("helper", "teacher"), world.client("pastor", "teacher")
    camp.admin.put(f"/api/teachers/{pastor.get('/api/me').json()['id']}/powers", json={"admin": False, "roles": ["pastor"]})
    own = {"name": "가상 답사", "owner_id": None, "due_on": None, "note": "", "done": False, "after": None}
    made = camp.admin.post(f"{camp.path}/steps/own", json=own).json()["id"]
    for client in (helper, pastor):
        assert client.get(f"{camp.path}/steps").status_code == 403
        assert client.put(f"{camp.path}/steps", json={"on": ALL}).status_code == 403
        assert client.post(f"{camp.path}/steps/own", json=own).status_code == 403
        assert client.put(f"{camp.path}/steps/own/{made}", json=own).status_code == 403
        assert client.delete(f"{camp.path}/steps/own/{made}").status_code == 403
        assert [step["name"] for step in shown(client, camp.event)["own_steps"]] == ["가상 답사"]
    assert world.visitor().get(f"{camp.path}/steps").status_code == 401
    assert camp.admin.get("/api/events/9999/steps").status_code == 409


# 끈 단계


def test_every_address_of_a_hidden_step_is_closed(world: World) -> None:
    camp = closed_camp(world)
    assert choose(camp).status_code == 200
    names = {
        "signup": [("PUT", "signup", camp.body), ("POST", "signup/open", None), ("POST", "signup/close", None), ("GET", "applications", None),
                   ("POST", "applications/1/accept", None)],
        "meals": [("GET", "meals", None), ("GET", "meals.xlsx", None), ("PUT", "teachers/1", {"meals": []}), ("DELETE", "teachers/1", None),
                  ("PUT", "applications/1/meals", {"meals": []})],
        "rooms": [("GET", "rooms/room", None), ("POST", "rooms/team/draft", {"size": 3}), ("PUT", "rooms/room/size", {"size": 3}),
                  ("POST", "rooms/room", {"name": "가상 방"}), ("PUT", "rooms/room/1", {"name": "가상 방"}), ("DELETE", "rooms/room/1", None),
                  ("PUT", "rooms/room/people/1", {"room_id": None})],
        "check": [("GET", "points", None), ("POST", "buses", {"name": "가상 버스"}), ("DELETE", "buses/1", None)],
        "notices": [("GET", "notices", None), ("PUT", "notices", {}), ("POST", "notices/approve", {})],
        "costs": [("GET", "receipts", None), ("GET", "settlement.xlsx", None), ("DELETE", "receipts/1", None), ("GET", "receipts/1/photo.jpg", None),
                  ("PUT", "receipts/1", {"spent_on": str(today()), "amount": 1, "kind": "기타"})],
        "review": [("GET", "review", None), ("PUT", "review", {"good": "가상 후기"})],
    }
    for calls in names.values():
        for method, address, body in calls:
            answer = camp.admin.request(method, f"{camp.path}/{address}", json=body)
            assert answer.status_code == 409 and "단계" in answer.json()["detail"], f"{method} {address} {answer.text}"
    receipt = {"spent_on": str(today()), "amount": "1000", "kind": "기타"}
    assert camp.admin.post(f"{camp.path}/receipts", data=receipt).status_code == 409
    assert camp.admin.get(f"{camp.path}/signup").status_code == 200  # 행사의 날짜와 장소는 언제나 필요하다.
    assert camp.admin.put(f"{camp.path}/me", json={"meals": []}).status_code == 200


def test_hidden_work_comes_back_as_it_was(world: World) -> None:
    camp = open_camp(world)
    made = camp.apply()
    camp.admin.post(f"{camp.path}/rooms/room/draft", json={"size": 3})
    camp.admin.post(f"{camp.path}/buses", json={"name": "가상 버스"})
    camp.admin.post(f"{camp.path}/receipts", data={"spent_on": str(today()), "amount": "9000", "kind": "간식"})
    camp.admin.put(f"{camp.path}/me", json={"meals": camp.meals()[:2]})
    camp.admin.post(f"{camp.path}/signup/close")

    def everything() -> list[Any]:
        return [camp.admin.get(f"{camp.path}/{name}").json() for name in ("signup", "meals", "rooms/room", "points", "receipts", "me")]

    before = everything()
    assert before[2]["rooms"] and before[4]["receipts"]
    assert choose(camp, "signup").status_code == 200
    hidden = camp.admin.get(f"{camp.path}/me").json()
    assert (hidden["joins"], hidden["chosen"], hidden["meals"]) == (True, [], [])  # 고른 식사는 남아 있지만 보이지 않는다.
    camp.admin.put(f"{camp.path}/me", json={"meals": []})  # 숨긴 동안 다시 눌러도 고른 식사를 잃지 않는다.
    assert choose(camp, *ALL).status_code == 200
    assert everything() == before
    assert camp.states() == {made["number"]: "waiting"}


def test_taking_applications_cannot_be_hidden(world: World) -> None:
    camp = open_camp(world)
    refused = choose(camp, "costs")
    assert refused.status_code == 409 and "신청을 받는 중" in refused.json()["detail"]
    found = camp.admin.get(f"{camp.path}/steps").json()
    assert found["on"] == ALL and set(found["locked"]) == {"signup", "meals"}
    made = camp.apply()  # 접수함에 있는 신청도 센다.
    camp.admin.post(f"{camp.path}/signup/close")
    refused = choose(camp, "costs")
    assert refused.status_code == 409 and "1명" in refused.json()["detail"]
    assert choose(camp, *without("meals")).status_code == 200  # 마감한 뒤에는 신청이 아닌 단계를 끌 수 있다.
    camp.admin.post(f"/api/orders/applications/{made['number']}/cancel")
    assert choose(camp, "costs").status_code == 200
    assert camp.admin.post(f"{camp.path}/signup/open").status_code == 409


def test_applications_can_be_hidden_after_the_event(world: World) -> None:
    camp = closed_camp(world)
    camp.admin.post(f"{camp.path}/signup/open")
    camp.apply()
    camp.shift(-33)
    camp.round()
    assert camp.admin.get(f"{camp.path}/steps").json()["locked"] == {}
    assert choose(camp).status_code == 200


def test_a_step_that_needs_applications_is_refused_alone(world: World) -> None:
    camp = closed_camp(world)
    for step in WITH_SIGNUP[1:]:
        assert choose(camp, step).status_code == 422
    assert shown(camp.admin, camp.event)["steps"] == ALL


# 식사 인원


def test_hidden_meals_leave_the_forms_but_not_the_records(world: World) -> None:
    camp = open_camp(world)
    made = camp.apply()
    meals, own = camp.meals(), f"/api/my-order/{made['receipt']}"
    refused = choose(camp, *without("meals"))
    assert refused.status_code == 409 and "식사" in refused.json()["detail"]
    camp.admin.post(f"{camp.path}/signup/close")
    assert choose(camp, *without("meals")).status_code == 200
    # 보호자의 화면과 선생님의 양식에서 빠진다.
    assert camp.outside.get(own).json()["event"]["meals"] == []
    form = camp.admin.get(f"{camp.path}/signup").json()
    assert form["meals"] == []
    # 숨긴 동안 신청을 다시 받고 양식을 저장해도 정한 식사와 고른 식사가 남는다. 기간을 줄여도 식사 인원 마감 때문에 막히지 않는다.
    assert camp.admin.post(f"{camp.path}/signup/open").status_code == 200
    assert camp.outside.get(f"/api/order-form/{camp.token}").json()["event"]["meals"] == []
    assert camp.outside.put(f"{own}/meals", json={"meals": []}).status_code == 409
    lock = (now() + timedelta(days=31)).isoformat()
    assert camp.save(meals=[], meals_lock_at=lock, place="가상 새 수련원").status_code == 200
    late = camp.apply("가상 바다", meals=[])
    camp.admin.post(f"{camp.path}/signup/close")
    assert choose(camp, *ALL).status_code == 200
    after = camp.admin.get(f"{camp.path}/signup").json()
    assert [meal["id"] for meal in after["meals"]] == meals and (after["place"], after["meals_lock_at"]) == ("가상 새 수련원", None)
    chosen = {row["number"]: row["meals"] for row in camp.board()["applications"]}
    assert chosen == {made["number"]: meals, late["number"]: []}


def test_the_meal_count_is_still_fixed_while_hidden(world: World) -> None:
    camp = open_camp(world, meals_lock_at=(now() + timedelta(days=1)).isoformat())
    made = camp.apply()
    camp.round()
    camp.admin.post(f"{camp.path}/signup/close")
    choose(camp, *without("meals"))
    with world.pool.connection() as conn:
        conn.execute("update event_forms set meals_lock_at = now() - interval '1 hour'")
    camp.round()
    camp.admin.post(f"/api/orders/applications/{made['number']}/cancel")
    choose(camp, *ALL)
    [first, *_] = camp.admin.get(f"{camp.path}/meals").json()["meals"]
    assert first["locked"] and (first["counts"]["children"], first["changed_to"]["children"]) == (1, 0)


# 공지, 후기, 인원 확인


def test_hidden_notices_are_not_sent_until_shown_again(world: World) -> None:
    camp, outbox = open_camp(world), Outbox()
    assert any("공지 문구" in todo["title"] for todo in _todos(camp))
    choose(camp, *without("notices"))
    assert not any("공지 문구" in todo["title"] for todo in _todos(camp))
    choose(camp, *ALL)
    camp.approve()
    camp.apply()
    camp.fill_box(now())
    assert camp.letters() == [("event_received", "waiting")]
    assert choose(camp, *without("notices")).status_code == 200
    assert camp.letters() == []
    camp.send_all(outbox)
    assert outbox.sent == [] and camp.letters() == []
    choose(camp, *ALL)
    assert camp.admin.get(f"{camp.path}/signup").json()["notices_approved"]  # 승인한 문구도 그대로다.
    camp.send_all(outbox)
    assert [template for _, template, _ in outbox.sent] == ["event_received"]


def _todos(camp: Camp) -> list[dict[str, Any]]:
    camp.round()
    return list(camp.admin.get("/api/todos").json())


def test_an_alert_problem_is_not_told_when_no_event_sends_notices(world: World) -> None:
    camp = open_camp(world)
    assert any("보호자 안내를 보내지 않습니다" in todo["title"] for todo in _todos(camp))
    choose(camp, *without("notices"))
    assert not any("보호자 안내를 보내지 않습니다" in todo["title"] for todo in _todos(camp))


def test_a_hidden_review_is_not_asked(world: World) -> None:
    camp = closed_camp(world)
    came = world.client("came", "teacher")
    came.put(f"{camp.path}/me", json={"meals": []})
    camp.shift(-33)
    camp.round()
    assert len(came.get("/api/todos").json()) == 1
    choose(camp, *without("review"))
    assert came.get("/api/todos").json() == []
    camp.round()
    assert came.get("/api/todos").json() == []
    choose(camp, *ALL)
    camp.round()
    assert len(came.get("/api/todos").json()) == 1


def test_the_tablet_forgets_an_event_without_a_check(world: World) -> None:
    camp = open_camp(world)
    rider = camp.apply()
    bus = camp.admin.post(f"{camp.path}/buses", json={"name": "가상 버스"}).json()[0]["id"]
    camp.shift(-30)
    path = f"/api/tablet/events/{camp.event}/bus/{bus}"
    tablet = world.client("tablet", "tablet")
    assert len(tablet.get("/api/tablet/events").json()) == 1
    assert choose(camp, *without("check")).status_code == 200
    assert tablet.get("/api/tablet/events").json() == []
    assert camp.admin.get(path).status_code == 409
    assert camp.admin.put(f"{path}/{rider['number']}", json={"here": True}).status_code == 409
    choose(camp, *ALL)
    assert camp.admin.put(f"{path}/{rider['number']}", json={"here": True}).status_code == 200
    refused = choose(camp, *without("check"))  # 아이를 확인하는 중에는 사라지지 않는다.
    assert refused.status_code == 409 and "인원" in refused.json()["detail"]


def test_the_wiki_record_leaves_out_hidden_steps(world: World) -> None:
    camp = closed_camp(world)
    camp.admin.post(f"{camp.path}/receipts", data={"spent_on": str(today()), "amount": "9000", "kind": "간식", "shop": "가상상회"})
    choose(camp)
    with world.pool.connection() as conn:
        found = event_record.record(conn, camp.event)
    assert (found["people"], found["cost"], found["suppliers"], found["reviews"]) == ({"children": None, "teachers": 0}, {}, [], [])
    camp.admin.put("/api/settings/modules", json={"on": ["events", "wiki"]})
    [record, *_] = camp.admin.get(f"/api/wiki/events/{camp.event}/materials").json()["materials"]
    assert "인원: 선생님 0명" in record["text"] and "비용" not in record["text"]


# 직접 추가한 단계


@pytest.fixture
def event(world: World) -> tuple[TestClient, str]:
    admin = world.client()
    admin.put("/api/settings/modules", json={"on": ["events"]})
    made = admin.post("/api/events", json={"name": "가상 캠프", "held_on": str(today() + timedelta(days=30))}).json()["id"]
    return admin, f"/api/events/{made}"


def own(name: str, **more: Any) -> dict[str, Any]:
    return {"name": name, "owner_id": None, "due_on": None, "note": "", "done": False, **more}


def order(admin: TestClient) -> list[tuple[str | None, str]]:
    [found] = admin.get("/api/events").json()["events"]
    return [(step["after"], step["name"]) for step in found["own_steps"]]


def test_own_steps_sit_between_the_basic_ones(event: tuple[TestClient, str]) -> None:
    admin, path = event

    def add(name: str, after: str | int | None) -> int:
        answer = admin.post(f"{path}/steps/own", json=own(name, after=after))
        assert answer.status_code == 201, answer.text
        return int(answer.json()["id"])

    last = add("가상 간식 준비", "rooms")
    first = add("가상 답사", None)
    second = add("가상 강사 섭외", first)
    add("가상 차량 예약", "form")
    add("가상 보험 가입", "rooms")
    assert order(admin) == [
        (None, "가상 답사"), (None, "가상 강사 섭외"), ("form", "가상 차량 예약"), ("rooms", "가상 보험 가입"), ("rooms", "가상 간식 준비"),
    ]
    # 옮기기. 순서를 보내지 않으면 자리는 그대로다.
    assert admin.put(f"{path}/steps/own/{last}", json=own("가상 간식 준비", after=first)).status_code == 200
    assert admin.put(f"{path}/steps/own/{second}", json=own("가상 강사 두 명 섭외")).status_code == 200
    assert order(admin) == [
        (None, "가상 답사"), (None, "가상 간식 준비"), (None, "가상 강사 두 명 섭외"), ("form", "가상 차량 예약"), ("rooms", "가상 보험 가입"),
    ]
    admin.put(f"{path}/steps/own/{first}", json=own("가상 답사", after=second))
    assert [name for _, name in order(admin)][:3] == ["가상 간식 준비", "가상 강사 두 명 섭외", "가상 답사"]
    # 기본 단계를 꺼도 직접 추가한 단계는 남는다.
    admin.put(f"{path}/steps", json={"on": []})
    assert len(order(admin)) == 5
    assert admin.post(f"{path}/steps/own", json=own("가상 단계", after=9999)).status_code == 409
    assert admin.post(f"{path}/steps/own", json=own("가상 단계", after="없는 단계")).status_code == 422
    assert admin.put(f"{path}/steps/own/{first}", json=own("가상 답사", after=first)).status_code == 409


def test_own_steps_have_an_owner_a_day_and_a_memo(world: World, event: tuple[TestClient, str]) -> None:
    admin, path = event
    helper = world.client("helper", "teacher").get("/api/me").json()["id"]
    tablet = world.client("tablet", "tablet").get("/api/me").json()["id"]
    day = str(today() + timedelta(days=10))
    body = own(" 가상 답사 ", owner_id=helper, due_on=day, note="가상 수련원의 방 수 확인", after="form")
    made = admin.post(f"{path}/steps/own", json=body).json()["id"]
    [step] = admin.get("/api/events").json()["events"][0]["own_steps"]
    assert step == {
        "id": made, "name": "가상 답사", "owner_id": helper, "owner": "helper 선생님", "due_on": day, "note": "가상 수련원의 방 수 확인", "done": False,
        "after": "form",
    }
    for wrong in ({"name": " "}, {"name": "가" * 41}, {"note": "가" * 201}, {"due_on": "내일"}, {"extra": 1}):
        assert admin.post(f"{path}/steps/own", json={**body, **wrong}).status_code == 422, wrong
    for teacher in (tablet, 9999):
        assert admin.post(f"{path}/steps/own", json={**body, "owner_id": teacher}).status_code == 409
    admin.post("/api/students", json={"name": "모의하늘", "grade": 3, "consent_signed_on": "2026-12-01"})
    assert admin.put(f"{path}/steps/own/{made}", json={**body, "note": "모의하늘 약 챙기기"}).status_code == 422
    assert "단어" in admin.put(f"{path}/steps/own/{made}", json={**body, "note": "하늘 사진"}).json()["warning"]

    # 날짜를 옮기면 끝내지 않은 단계의 날짜도 함께 옮긴다.
    done = admin.post(f"{path}/steps/own", json=own("가상 계약", due_on=day, done=True, after=made)).json()["id"]
    admin.put(path, json={"name": "가상 캠프", "held_on": str(today() + timedelta(days=37))})
    days = {step["id"]: step["due_on"] for step in admin.get("/api/events").json()["events"][0]["own_steps"]}
    assert days == {made: str(today() + timedelta(days=17)), done: day}


def test_own_steps_are_removed_and_put_back(event: tuple[TestClient, str]) -> None:
    admin, path = event
    first = admin.post(f"{path}/steps/own", json=own("가상 답사", after=None)).json()["id"]
    second = admin.post(f"{path}/steps/own", json=own("가상 계약", after=first)).json()["id"]
    admin.post(f"{path}/steps/own", json=own("가상 차량 예약", after=second))
    other = admin.post("/api/events", json={"name": "가상 소풍", "held_on": "2027-05-05", "steps": []}).json()["id"]
    assert admin.delete(f"/api/events/{other}/steps/own/{second}").status_code == 409  # 다른 행사의 단계
    assert admin.put(f"/api/events/{other}/steps/own/{second}", json=own("가상 단계")).status_code == 409
    assert admin.post(f"/api/events/{other}/steps/own", json=own("가상 단계", after=second)).status_code == 409
    assert admin.delete(f"/api/events/{other}").status_code == 200
    assert admin.delete(f"{path}/steps/own/{second}").status_code == 200
    assert [name for _, name in order(admin)] == ["가상 답사", "가상 차량 예약"]
    admin.post(f"{path}/steps/own", json=own("가상 계약", after=first))
    assert [name for _, name in order(admin)] == ["가상 답사", "가상 계약", "가상 차량 예약"]
    assert admin.delete(path).status_code == 200


def test_steps_need_the_event_module(event: tuple[TestClient, str]) -> None:
    admin, path = event
    admin.put("/api/settings/modules", json={"on": []})
    assert admin.get(f"{path}/steps").status_code == 403
    assert admin.post(f"{path}/steps/own", json=own("가상 답사", after=None)).status_code == 403
