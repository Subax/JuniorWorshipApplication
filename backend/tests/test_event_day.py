"""행사 운영: 식수, 방과 조, 당일 확인, 후기, 결산, 기록 모음."""

import io
import json
import random
from collections import Counter
from datetime import timedelta
from typing import Any

import pytest
from openpyxl import load_workbook
from fastapi.testclient import TestClient
from PIL import Image

from app import event_record, signups
from app.deps import now, today
from conftest import PASSWORD, World, picture
from event_help import NAMES, Camp, open_camp


def rows_of(body: bytes) -> list[list[Any]]:
    return [list(row) for row in load_workbook(io.BytesIO(body)).active.iter_rows(values_only=True)]


def kitchen(camp: Camp) -> dict[str, Any]:
    return dict(camp.admin.get(f"{camp.path}/meals").json())


# 식수


@pytest.mark.parametrize("seed", [1, 2])
def test_sixty_mixed_applications_count_the_same_as_a_plain_tally(world: World, seed: int) -> None:
    """명세서 5장의 통과 기준. 화면을 거치지 않고 따로 적어 둔 표를 세어 끼니별 인원과 비교한다."""
    camp, rng = open_camp(world, capacity=50), random.Random(seed)
    meals, headers = camp.meals(), camp.phone()
    book: dict[int, dict[str, Any]] = {}
    """신청 번호 → 직접 적은 {자리, 끼니, 알레르기, 링크}"""
    for index in range(60):
        chosen = rng.sample(meals, rng.randint(0, len(meals)))
        allergies = rng.choice([[], [], ["땅콩"], ["우유", "달걀"], ["가상 과일"]])
        made = camp.apply(
            f"가상 {NAMES[index % 8]}", 1 + index % 6, meals=chosen, gender=rng.choice(["남", "여"]), bus=rng.random() < 0.5,
            allergies=allergies, medicine="", health_agreed=True,
        )
        book[made["number"]] = {
            "seat": index < 50, "meals": set(chosen), "allergies": allergies, "receipt": made["receipt"], "name": made["deposit_name"],
        }
    camp.round()
    for number, note in list(book.items()):  # 변경, 입금, 취소를 무작위로 섞는다.
        dice = rng.random()
        if dice < 0.25:
            note["meals"] = set(rng.sample(meals, rng.randint(0, len(meals))))
            assert camp.outside.put(f"/api/my-order/{note['receipt']}/meals", json={"meals": list(note["meals"])}).status_code == 200
        elif dice < 0.4 and note["seat"]:
            camp.pay(headers, note["name"], 50_000)
        elif dice < 0.55:
            camp.admin.post(f"/api/orders/applications/{number}/cancel")
            note["seat"], note["gone"] = False, True
        if rng.random() < 0.2:
            camp.outside = world.guardian()
            camp.round()
    camp.pass_undo()
    # 자리 안내를 받은 가정은 순서대로다. 절반만 수락한다.
    waiting = [number for number, note in book.items() if not note["seat"] and not note.get("gone")]
    offered = [number for number, state in camp.states().items() if state == "offered"]
    assert offered == waiting[: len(offered)] and offered
    for number in offered[::2]:
        assert camp.admin.post(f"{camp.path}/applications/{number}/accept").status_code == 200
        book[number]["seat"] = True

    live = [note for note in book.values() if note["seat"]]
    known = set(signups.ALLERGIES)
    for meal in kitchen(camp)["meals"]:
        eating = [note for note in live if meal["id"] in note["meals"]]
        kinds = Counter(kind if kind in known else "기타" for note in eating for kind in note["allergies"])
        assert meal["counts"] == {
            "children": len(eating), "teachers": 0, "special": sum(bool(note["allergies"]) for note in eating), "allergies": dict(kinds),
        }


def test_after_the_lock_only_the_changed_meals_are_shown_apart(world: World) -> None:
    camp = open_camp(world)
    meals = camp.meals()
    camp.apply(allergies=["땅콩", "노을이만 못 먹는 것"], medicine="", health_agreed=True)
    second = camp.apply("가상 바다", meals=meals[:2])
    helper = world.client("helper", "teacher")
    assert helper.put(f"{camp.path}/me", json={"meals": meals[1:]}).json()["chosen"] == meals[1:]
    assert helper.put(f"{camp.path}/me", json={"meals": [9999]}).status_code == 422
    camp.save(meals_lock_at=(now() - timedelta(minutes=1)).isoformat())
    locked = kitchen(camp)
    assert [(meal["counts"]["children"], meal["counts"]["teachers"]) for meal in locked["meals"]] == [(2, 0), (2, 1), (1, 1), (1, 1), (1, 1)]
    assert locked["changed"] == [] and all(meal["locked"] for meal in locked["meals"])

    camp.admin.put(f"{camp.path}/applications/{second['number']}/meals", json={"meals": meals[:1]})
    changed = kitchen(camp)
    assert [(meal["id"], meal["counts"]["children"], meal["changed_to"]["children"]) for meal in changed["changed"]] == [(meals[1], 2, 1)]
    sheet = rows_of(camp.admin.get(f"{camp.path}/meals.xlsx").content)
    assert sheet[2][1:] == ["점심", 2, 0, 2, 1, "기타 1, 땅콩 1"]
    assert sheet[-1][1:] == ["저녁", 1, 1, 2, 1, "기타 1, 땅콩 1"] and ["마감 뒤 바뀐 끼니"] == [row[0] for row in sheet if row[0] and "마감 뒤" in row[0]]
    assert not any(secret in str(sheet) for secret in ("노을", "바다", "helper", "0000"))
    # 되돌리면 표시가 사라지고, 마감을 미루면 고정이 풀린다.
    camp.admin.put(f"{camp.path}/applications/{second['number']}/meals", json={"meals": meals[:2]})
    assert kitchen(camp)["changed"] == []
    camp.save(meals_lock_at=(now() + timedelta(days=5)).isoformat())
    assert not any(meal["locked"] for meal in kitchen(camp)["meals"])


def test_children_without_health_answers_are_counted_for_the_teacher(world: World) -> None:
    """동의하지 않은 가정을 알레르기가 없는 아이로 보면 안 된다. 식당 전달표의 숫자는 그대로 둔다."""
    camp = open_camp(world)
    camp.apply(allergies=[], medicine="", health_agreed=True)
    silent = camp.apply("가상 바다")
    assert kitchen(camp)["unanswered"] == 1 and kitchen(camp)["meals"][0]["counts"]["special"] == 0
    camp.admin.post(f"/api/orders/applications/{silent['number']}/cancel")
    assert kitchen(camp)["unanswered"] == 0
    # 알레르기를 묻지 않은 행사에는 받지 않은 답이 없다.
    camp.apply("가상 하늘")
    camp.save(asks=["gender", "bus"])
    assert kitchen(camp)["unanswered"] == 0


# 방과 조


def rooms(camp: Camp, kind: str = "room", size: int | None = None) -> dict[str, Any]:
    path = f"{camp.path}/rooms/{kind}"
    return dict((camp.admin.post(f"{path}/draft", json={"size": size}) if size else camp.admin.get(path)).json())


def test_rooms_split_by_gender_and_keep_what_a_person_moved(world: World) -> None:
    camp = open_camp(world)
    for index in range(14):
        camp.apply(f"가상 {NAMES[index % 8]}", 1 + index % 6, gender="남" if index % 2 else "여")
    found = rooms(camp, size=4)
    assert found["notice"] is None and found["unplaced"] == []
    assert [len(room["people"]) for room in found["rooms"]] == [3, 4, 3, 4]
    for room in found["rooms"]:
        assert {child["gender"] for child in room["people"]} == {room["gender"]} and not room["mixed"]
        assert [child["grade"] for child in room["people"]] == sorted(child["grade"] for child in room["people"])

    moved, left_out = found["rooms"][0]["people"][0]["number"], found["rooms"][1]["people"][0]["number"]
    target = found["rooms"][1]["id"]
    path = f"{camp.path}/rooms/room"
    camp.admin.put(f"{path}/people/{moved}", json={"room_id": target})
    camp.admin.put(f"{path}/people/{left_out}", json={"room_id": None})
    camp.admin.put(f"{path}/{found['rooms'][3]['id']}", json={"name": "별빛방", "gender": "여"})
    camp.apply("가상 새벽", 2, gender="남")
    again = rooms(camp, size=4)
    where = {child["number"]: room["id"] for room in again["rooms"] for child in room["people"]}
    assert where[moved] == target and left_out not in where
    assert [child["number"] for child in again["unplaced"]] == [left_out]
    assert "별빛방" in {room["name"] for room in again["rooms"]}
    assert len(where) == 14 and all(len(room["people"]) <= 4 and not room["mixed"] for room in again["rooms"])
    # 취소한 아이는 배정에서 빠진다.
    camp.admin.post(f"/api/orders/applications/{moved}/cancel")
    assert moved not in {child["number"] for room in rooms(camp)["rooms"] for child in room["people"]}


def test_rooms_without_gender_say_so(world: World) -> None:
    camp = open_camp(world, asks=[])
    for name in NAMES[:5]:
        camp.apply(f"가상 {name}")
    found = rooms(camp, size=3)
    assert "성별을 받지 않은 행사" in found["notice"] and found["unplaced"] == []
    assert rooms(camp, "team", 3)["notice"] is None


def test_teams_mix_grades_and_genders(world: World) -> None:
    camp = open_camp(world)
    for index in range(12):
        camp.apply(f"가상 {NAMES[index % 8]}", 1 + index // 4, gender="남" if index % 2 else "여")
    teams = rooms(camp, "team", 4)["rooms"]
    assert [team["name"] for team in teams] == ["1조", "2조", "3조"]
    for team in teams:
        assert len(team["people"]) == 4
        assert {child["gender"] for child in team["people"]} == {"남", "여"} and len({child["grade"] for child in team["people"]}) >= 2


def test_undoing_a_move_goes_back_to_before_and_the_size_stays(world: World) -> None:
    camp = open_camp(world)
    for index in range(6):
        camp.apply(f"가상 {NAMES[index]}", 1 + index, gender="남")
    path = f"{camp.path}/rooms/room"
    assert rooms(camp)["size"] is None
    new = camp.admin.post(path, json={"name": "가상 201호"}).json()
    child = new["unplaced"][0]["number"]
    camp.admin.put(f"{path}/people/{child}", json={"room_id": new["rooms"][0]["id"]})
    undone = camp.admin.put(f"{path}/people/{child}", json={"room_id": None, "by_hand": False}).json()
    assert all(not each["by_hand"] for each in undone["unplaced"]) and len(undone["unplaced"]) == 6
    drafted = rooms(camp, size=3)
    assert drafted["unplaced"] == [] and drafted["size"] == 3  # 되돌린 아이도 초안에 들어간다.
    # 초안이 정한 자리로 되돌리면 다음 초안에서 다시 나눈다.
    first, second = drafted["rooms"][0], drafted["rooms"][1]
    child = first["people"][0]["number"]
    camp.admin.put(f"{path}/people/{child}", json={"room_id": second["id"]})
    back = camp.admin.put(f"{path}/people/{child}", json={"room_id": first["id"], "by_hand": False}).json()
    assert not any(each["by_hand"] for room in back["rooms"] for each in room["people"])
    assert camp.admin.put(f"{path}/size", json={"size": 5}).json()["size"] == 5
    assert rooms(camp)["size"] == 5 and rooms(camp, "team")["size"] is None


# 당일 확인


def test_the_tablet_checks_the_bus_and_meals_with_names_only(world: World) -> None:
    camp = open_camp(world)
    rider = camp.apply(allergies=["땅콩"], medicine="", health_agreed=True)
    walker = camp.apply("가상 바다", bus=False)
    tablet = world.client("tablet", "tablet")
    points = camp.admin.post(f"{camp.path}/buses", json={"name": "가는 버스"}).json()
    assert [(point["kind"], point["expected"]) for point in points[:2]] == [("bus", 1), ("meal", 2)]
    bus, meal = points[0]["id"], points[1]["id"]
    assert tablet.get("/api/tablet/events").json() == []
    assert tablet.get(f"/api/tablet/events/{camp.event}/bus/{bus}").status_code == 403  # 행사 날이 아니다.
    camp.shift(-30)
    [event] = tablet.get("/api/tablet/events").json()
    assert event["name"] == "가상 겨울캠프" and event["points"][0]["here"] == 0
    path = f"/api/tablet/events/{camp.event}"
    world.client("guide", "teacher")
    assert tablet.post("/api/tablet/events/unlock", json={"login_id": "guide", "password": PASSWORD}).status_code == 200
    assert tablet.get(f"{path}/bus/{bus}").json() == [{"number": rider["number"], "name": "가상 노을", "grade": 3, "here": False}]
    for _ in range(2):
        assert tablet.put(f"{path}/bus/{bus}/{rider['number']}", json={"here": True}).status_code == 200
    assert tablet.put(f"{path}/bus/{bus}/{walker['number']}", json={"here": True}).status_code == 409
    tablet.put(f"{path}/meal/{meal}/{walker['number']}", json={"here": True})
    seen = {(point["kind"], point["id"]): point["here"] for point in camp.admin.get(f"{camp.path}/points").json()}
    assert (seen["bus", bus], seen["meal", meal]) == (1, 1)
    tablet.put(f"{path}/bus/{bus}/{rider['number']}", json={"here": False})
    assert tablet.get("/api/tablet/events").json()[0]["points"][0]["here"] == 0


def test_the_tablet_asks_for_a_teacher_before_showing_names(world: World) -> None:
    camp = open_camp(world)
    rider = camp.apply(allergies=["땅콩"], medicine="", health_agreed=True)
    bus = camp.admin.post(f"{camp.path}/buses", json={"name": "가는 버스"}).json()[0]["id"]
    camp.shift(-30)
    guide = world.client("guide", "teacher").get("/api/me").json()["id"]
    device, unlock = world.client("tablet", "tablet"), "/api/tablet/events/unlock"
    people = f"/api/tablet/events/{camp.event}/bus/{bus}"
    one = f"{people}/{rider['number']}"

    def closed(client: TestClient) -> bool:
        answers = {client.get(people).status_code, client.put(one, json={"here": True}).status_code}
        assert len(answers) == 1 and answers <= {200, 403}
        return answers == {403}

    # 행사 이름과 인원 수에는 아이 이름이 없어 그대로 보인다.
    assert len(device.get("/api/tablet/events").json()) == 1 and "가상 노을" not in device.get("/api/tablet/events").text
    assert closed(device) and device.post("/api/tablet/events/keep").json() == {"open": False}
    # 401을 보내면 태블릿이 연결이 끊긴 것으로 알기 때문에 403으로 답한다.
    for body in ({"password": PASSWORD}, {"login_id": "guide", "password": "wrong"}, {"login_id": "tablet", "password": PASSWORD}):
        assert device.post(unlock, json=body).status_code == 403
    assert closed(device)
    assert device.post(unlock, json={"login_id": "guide", "password": PASSWORD}).status_code == 200
    assert not closed(device) and device.post("/api/tablet/events/keep").json() == {"open": True}
    assert device.get("/api/me").json()["role"] == "tablet" and device.get("/api/students").status_code == 403
    with world.pool.connection() as conn:
        assert conn.execute("select marked_by from event_marks").fetchone() == {"marked_by": guide}
        log = conn.execute("select teacher_id from audit.access_log where action = '행사 인원 확인' order by id desc limit 1").fetchone()
        assert log == {"teacher_id": guide}
        # 만지지 않은 채 시간이 지나면 닫히고, 이름을 읽는 것만으로는 시간이 늘지 않는다.
        conn.execute("update sessions set check_until = now() + interval '1 minute' where check_by is not null")
    device.get(people), device.get("/api/tablet/events")
    with world.pool.connection() as conn:
        soon = "select check_until < now() + interval '2 minutes' as soon from sessions where check_by is not null"
        assert conn.execute(soon).fetchone() == {"soon": True}
        device.post("/api/tablet/events/keep")
        assert conn.execute(soon).fetchone() == {"soon": False}
        conn.execute("update sessions set check_until = now() - interval '1 second' where check_by is not null")
    assert closed(device) and device.post("/api/tablet/events/keep").json() == {"open": False}
    # 아이들 화면으로 나가면 바로 닫힌다.
    device.post(unlock, json={"login_id": "guide", "password": PASSWORD})
    assert device.delete(unlock).status_code == 200 and closed(device)


def test_a_teacher_device_uses_the_password_of_the_teacher_who_opened_it(world: World) -> None:
    camp = open_camp(world)
    bus = camp.admin.post(f"{camp.path}/buses", json={"name": "가는 버스"}).json()[0]["id"]
    camp.shift(-30)
    device, unlock = world.client("guide", "teacher"), "/api/tablet/events/unlock"
    people = f"/api/tablet/events/{camp.event}/bus/{bus}"
    assert device.get(people).status_code == 200  # 업무 화면에서는 다시 묻지 않는다.
    device.post("/api/student-screen")
    assert device.get(people).status_code == 403
    assert device.post(unlock, json={"password": PASSWORD}).status_code == 200
    assert device.get(people).status_code == 200
    # 업무 화면으로 돌아갔다가 다시 아이들 화면으로 바꾸면 처음부터 묻는다.
    device.post("/api/student-screen/leave", json={"password": PASSWORD})
    device.post("/api/student-screen")
    assert device.get(people).status_code == 403
    # 로그인과 같은 잠금 규칙을 쓴다.
    for _ in range(5):
        assert device.post(unlock, json={"password": "wrong"}).status_code == 403
    refused = device.post(unlock, json={"password": PASSWORD})
    assert refused.status_code == 403 and "잠겼습니다" in refused.json()["detail"]


# 후기


def test_teachers_who_came_are_asked_the_day_after(world: World) -> None:
    camp = open_camp(world)
    camp.apply("모의 여름")
    came, stayed = world.client("came", "teacher"), world.client("stayed", "teacher")
    came.put(f"{camp.path}/me", json={"meals": []})
    camp.shift(-32)  # 오늘이 마지막 날
    camp.round()
    assert came.get("/api/todos").json() == []
    path = f"{camp.path}/review"
    assert came.put(path, json={"good": "가상 후기"}).status_code == 409
    camp.shift(-1)
    camp.round()
    [todo] = came.get("/api/todos").json()
    assert todo["href"] == f"#/events/{camp.event}/review" and stayed.get("/api/todos").json() == []

    assert came.put(path, json={}).status_code == 422
    assert came.put(path, json={"good": "모의 여름이가 잘 웃었습니다"}).status_code == 422  # 명단에 없는 신청자의 이름
    assert came.put(path, json={"good": "밤 산책이 좋았습니다", "next": "간식을 더 준비"}).status_code == 200
    camp.round()
    assert came.get("/api/todos").json() == []
    came.put(path, json={"good": "밤 산책이 좋았습니다", "bad": "버스가 늦었습니다"})
    shown = stayed.get(path).json()
    assert [(row["question"], row["text"]) for row in shown["answers"]] == [("bad", "버스가 늦었습니다"), ("good", "밤 산책이 좋았습니다")]
    assert shown["written"] == 1 and "came" not in str(shown) and shown["mine"] == {}


# 결산


def test_receipts_and_deposits_make_the_settlement(world: World) -> None:
    camp = open_camp(world)
    headers, paid = camp.phone(), camp.apply()
    camp.apply("가상 바다")
    camp.pay(headers, paid["deposit_name"], 50_000)
    camp.round()
    helper, other = world.client("helper", "teacher"), world.client("other", "teacher")
    path = f"{camp.path}/receipts"
    exif = Image.Exif()
    exif[0x010E] = "secret place"
    form = {"spent_on": str(today()), "amount": "12000", "kind": "간식", "shop": "=가상상회"}
    made = helper.post(path, data=form, files={"photo": ("r.jpg", picture(0, exif=exif), "image/jpeg")})
    assert made.status_code == 201, made.text
    first = made.json()["id"]
    second = camp.admin.post(path, data={**form, "amount": "30000", "kind": "숙소", "shop": "가상 수련원"}).json()["id"]
    assert helper.post(path, data={**form, "amount": "0"}).status_code == 422
    assert helper.post(path, data={**form, "kind": "없는 분류"}).status_code == 422
    assert helper.post(path, data=form, files={"photo": ("r.jpg", b"not a photo", "image/jpeg")}).status_code == 422

    photo = helper.get(f"{path}/{first}/photo.jpg")
    assert photo.status_code == 200 and b"secret place" not in photo.content
    assert other.get(f"{path}/{first}/photo.jpg").status_code == 403
    assert camp.admin.get(f"{path}/{second}/photo.jpg").status_code == 404
    assert [row["id"] for row in helper.get(path).json()["receipts"]] == [first]
    assert helper.put(f"{path}/{second}", json={"spent_on": str(today()), "amount": 1, "kind": "기타"}).status_code == 403
    assert helper.put(f"{path}/{first}", json={"spent_on": str(today()), "amount": 13_000, "kind": "간식", "shop": "=가상상회"}).status_code == 200

    assert camp.admin.get(path).json()["totals"] == {
        "income": 50_000, "deposits": 1, "spent": 43_000, "left": 7_000, "by_kind": {"숙소": 30_000, "간식": 13_000},
    }
    body = camp.admin.get(f"{camp.path}/settlement.xlsx").content
    sheet = rows_of(body)
    assert ["수입", "참가비 입금 1건", 50_000] == sheet[2][:3] and ["남은 돈", None, 7_000] == sheet[6][:3]
    assert "노을" not in str(sheet)
    assert not any(cell.data_type == "f" for row in load_workbook(io.BytesIO(body)).active.iter_rows() for cell in row)
    helper.delete(f"{path}/{first}")
    assert camp.admin.get(path).json()["totals"]["spent"] == 30_000


# 기록 모음


def test_the_record_has_every_part_and_no_personal_details(world: World) -> None:
    camp = open_camp(world)
    headers = camp.phone()
    camp.admin.post("/api/students", json={"name": "모의하늘", "grade": 3, "consent_signed_on": "2026-12-01"})
    paid = camp.apply("모의노을", allergies=["땅콩"], medicine="가상 감기약", health_agreed=True)
    camp.apply("모의 바다", meals=[])
    camp.pay(headers, paid["deposit_name"], 50_000)
    camp.round()
    helper = world.client("helper", "teacher")
    helper.put(f"{camp.path}/me", json={"meals": camp.meals()[:1]})
    camp.admin.post(f"{camp.path}/receipts", data={"spent_on": str(today()), "amount": "9000", "kind": "준비물", "shop": "가상문구"})
    camp.shift(-40)
    helper.put(f"{camp.path}/review", json={"good": "밤 산책이 좋았습니다", "next": "간식을 더 준비"})
    with world.pool.connection() as conn:  # 후기를 쓴 뒤에 명단에 들어온 이름도 가린다.
        conn.execute("update event_reviews set text = '노을이와 모의하늘, 010-0000-0001' where question = 'next'")
        found = event_record.record(conn, camp.event)
    start = today() - timedelta(days=10)
    assert (found["name"], found["starts_on"], found["ends_on"], found["place"]) == (
        "가상 겨울캠프", str(start), str(start + timedelta(days=2)), "가상 수련원",
    )
    assert found["people"] == {"children": 2, "teachers": 1}
    assert found["meals"][0] == {"name": f"{start.month}월 {start.day}일 점심", "count": 2} and len(found["meals"]) == 5
    assert found["cost"] == {"income": 50_000, "spent": 9_000, "by_kind": {"준비물": 9_000}}
    assert found["suppliers"] == [{"name": "가상문구", "kind": "준비물"}]
    [review] = found["reviews"]
    assert review["text"].startswith("좋았던 점: 밤 산책이 좋았습니다\n다음에 바꿀 점: ")
    text = json.dumps(found, ensure_ascii=False)
    for secret in ("노을", "바다", "하늘", "010-", "땅콩", "감기약", "helper"):
        assert secret not in text, secret


def test_an_event_without_a_form_still_has_a_record(world: World) -> None:
    admin = world.client()
    event = admin.post("/api/events", json={"name": "가상 소풍", "held_on": "2026-05-05"}).json()["id"]
    with world.pool.connection() as conn:
        found = event_record.record(conn, event)
    assert (found["ends_on"], found["people"], found["meals"]) == ("2026-05-05", {"children": 0, "teachers": 0}, [])
