"""행사 공지: 문구 승인, 다섯 때의 발송, 상태가 바뀐 가정 제외."""

from collections import Counter

from conftest import World
from event_help import Camp, open_camp
from test_alerts import Outbox


def sent(outbox: Outbox) -> list[tuple[str, str]]:
    return [(template, variables["번호"]) for _, template, variables in outbox.sent]


def test_nothing_goes_out_until_a_person_approves_the_texts(world: World) -> None:
    camp, outbox = open_camp(world), Outbox()
    made = camp.apply()
    camp.send_all(outbox)
    assert outbox.sent == [] and camp.letters() == []
    [todo] = [todo for todo in camp.admin.get("/api/todos").json() if "공지 문구" in todo["title"]]
    assert todo["href"] == f"#/events/{camp.event}/notices"
    camp.approve()
    camp.send_all(outbox)
    camp.send_all(outbox)
    assert sent(outbox) == [("event_received", str(made["number"]))]
    assert "노을" not in str(outbox.sent) and outbox.sent[0][2]["계좌"] == "가상은행 000-00-000000 가상교회"
    assert not any("공지 문구" in todo["title"] for todo in camp.admin.get("/api/todos").json())
    [letter] = camp.admin.get("/api/orders/letters").json()
    assert letter["name"] == "행사 신청 확인" and "#{" not in letter["text"]


def test_changing_a_text_or_a_date_needs_a_new_approval(world: World) -> None:
    camp, outbox = open_camp(world), Outbox()
    camp.apply()
    camp.approve()
    camp.round()
    assert camp.letters() == []  # 발송 업체가 연결되지 않은 동안에는 만들지 않는다.
    camp.round(outbox)
    assert camp.letters() == [("event_received", "waiting")]
    path = f"{camp.path}/notices"
    texts = {each["moment"]: each["text"] for each in camp.admin.get(path).json()["notices"]}
    assert camp.admin.put(path, json=texts).json()["approved_at"]  # 같은 문구를 저장하면 승인이 남는다.
    assert camp.admin.put(path, json={**texts, "eve": ""}).status_code == 422
    changed = {**texts, "received": "새로 쓴 가상 안내"}
    assert camp.admin.put(path, json=changed).json()["approved_at"] is None
    camp.send_all(outbox)
    assert outbox.sent == [] and camp.letters() == []  # 이전 문구의 안내는 거둔다.
    assert camp.admin.post(f"{path}/approve", json=texts).status_code == 409  # 다른 문구를 보고 승인할 수 없다.
    assert camp.admin.post(f"{path}/approve", json=changed).json()["approved_by"] == "admin 선생님"
    camp.send_all(outbox)
    assert [variables["안내"] for _, _, variables in outbox.sent] == ["새로 쓴 가상 안내"]
    camp.save(note="안내만 바꿈")
    assert camp.admin.get(path).json()["approved_at"]
    camp.save(gathering="아침 10시 교회 앞")
    assert camp.admin.get(path).json()["approved_at"] is None


def test_a_name_in_a_text_is_refused(world: World) -> None:
    camp = open_camp(world)
    camp.admin.post("/api/students", json={"name": "모의하늘", "grade": 3, "consent_signed_on": "2026-12-01"})
    path = f"{camp.path}/notices"
    texts = {each["moment"]: each["text"] for each in camp.admin.get(path).json()["notices"]}
    assert camp.admin.put(path, json={**texts, "eve": "모의하늘 보호자께"}).status_code == 422
    assert camp.save(supplies="모의하늘의 가방").status_code == 422


def test_each_notice_goes_at_its_time_to_the_right_families(world: World) -> None:
    """신청 마감은 20일 뒤, 행사는 30일 뒤부터 32일 뒤까지."""
    camp, outbox = open_camp(world), Outbox()
    headers = camp.phone()
    paid, unpaid, gone = (camp.apply(f"가상 {name}") for name in ("노을", "바다", "하늘"))
    camp.approve()
    camp.round()
    camp.pay(headers, paid["deposit_name"], 50_000)
    camp.outside.delete(f"/api/my-order/{gone['receipt']}")
    camp.send_all(outbox)
    # 보내기 전에 입금한 가정에는 신청 확인 대신 참가 확정만 간다.
    assert sorted(sent(outbox)) == [("event_paid", str(paid["number"])), ("event_received", str(unpaid["number"]))]

    def on(days: int, hour: int = 11) -> list[tuple[str, str]]:
        outbox.sent.clear()
        for _ in range(2):
            camp.send_all(outbox, camp.at(days, hour))
        return sent(outbox)

    both = {"paid": str(paid["number"]), "unpaid": str(unpaid["number"])}
    assert on(16) == []
    assert on(17, 8) == []  # 정한 시각(10시)보다 이르다.
    assert on(17) == [("event_unpaid", both["unpaid"])]
    assert on(18) == []
    assert on(23) == [("event_soon", both["paid"])]
    assert outbox.sent == [] or outbox.sent[0][2]["준비물"] == "세면도구와 겉옷"
    assert on(28) == []
    assert on(29) == [("event_soon", both["paid"])]
    assert "내일" in outbox.sent[0][2]["안내"]
    assert on(31) == []
    assert on(33) == [("event_after", both["paid"])]
    assert on(34) == []


def test_a_family_whose_state_changed_just_before_sending_gets_nothing(world: World) -> None:
    camp, outbox = open_camp(world), Outbox()
    headers, first, second = camp.phone(), camp.apply(), camp.apply("가상 바다")
    camp.approve()
    camp.send_all(outbox)
    outbox.sent.clear()
    camp.fill_box(camp.at(17))  # 두 가정의 입금 안내가 편지함에 들어간다.
    assert Counter(camp.letters())[("event_unpaid", "waiting")] == 2
    camp.pay(headers, first["deposit_name"], 50_000)
    camp.outside.delete(f"/api/my-order/{second['receipt']}")
    camp.send_all(outbox, camp.at(17))
    assert sent(outbox) == [("event_paid", str(first["number"]))]
    # 연결을 해제했다가 다시 연결해도 확정 안내는 두 번 가지 않는다.
    [deposit] = camp.deposits()
    camp.admin.post(f"/api/orders/deposits/{deposit['id']}/release")
    camp.admin.post(f"/api/orders/deposits/{deposit['id']}/link", json={"number": first["number"]})
    camp.send_all(outbox)
    assert sent(outbox) == [("event_paid", str(first["number"]))]


def test_a_waiting_family_hears_about_the_seat_and_its_deadline(world: World) -> None:
    camp, outbox = open_camp(world, capacity=1), Outbox()
    first, second = camp.apply(), camp.apply("가상 바다")
    camp.approve()
    camp.send_all(outbox)
    assert sent(outbox) == [("event_received", str(first["number"]))]
    camp.admin.post(f"/api/orders/applications/{first['number']}/cancel")
    camp.pass_undo()
    camp.round()
    outbox.sent.clear()
    camp.send_all(outbox, camp.at(0))
    assert sent(outbox) == [("event_seat", str(second["number"]))]
    assert "21시" in outbox.sent[0][2]["기한"]
    camp.outside.post(f"/api/my-order/{second['receipt']}/accept")
    outbox.sent.clear()
    camp.send_all(outbox)
    assert sent(outbox) == [("event_received", str(second["number"]))]


def test_the_teacher_sees_whether_the_offered_family_was_told(world: World) -> None:
    """알림톡이 나가지 않았는데 모르고 있으면 그 가정은 자리를 잃는다."""
    camp, outbox = open_camp(world, capacity=1), Outbox()
    first, second = camp.apply(), camp.apply("가상 바다")

    def told() -> dict[int, bool | None]:
        return {row["number"]: row["told"] for row in camp.board()["applications"]}

    assert told() == {first["number"]: None, second["number"]: None}  # 자리 안내를 받을 차례가 아니다.
    camp.admin.post(f"/api/orders/applications/{first['number']}/cancel")
    camp.pass_undo()
    camp.round()
    camp.send_all(outbox, camp.at(0))  # 문구를 승인하지 않아 나가지 않는다.
    assert outbox.sent == [] and told()[second["number"]] is False
    camp.approve()
    camp.fill_box(camp.at(0))  # 보낼 편지함에 있을 뿐이다.
    assert told()[second["number"]] is False
    camp.send_all(outbox, camp.at(0))
    assert sent(outbox) == [("event_seat", str(second["number"]))] and told()[second["number"]] is True
    # 새 기한으로 다시 안내하면 이전에 보낸 안내로 치지 않는다.
    with world.pool.connection() as conn:
        conn.execute("update orders set offered_until = offered_until + interval '1 day' where number = %s", (second["number"],))
    assert told()[second["number"]] is False


def test_drafts_when_automatic_sending_is_off_and_the_group_text(world: World) -> None:
    camp, outbox = open_camp(world), Outbox()
    orders = camp.admin.get("/api/settings").json()["values"]["orders"]
    camp.admin.put("/api/settings/orders", json={**orders, "auto_send": False})
    made = camp.apply()
    camp.approve()
    camp.send_all(outbox)
    assert camp.letters() == [("event_received", "draft")] and outbox.sent == []
    notices = {each["moment"]: each for each in camp.admin.get(f"{camp.path}/notices").json()["notices"]}
    assert [moment for moment, each in notices.items() if each["group_text"]] == ["unpaid", "week", "eve", "after"]
    text = notices["week"]["group_text"]
    assert "아침 9시 교회 앞" in text and "세면도구" in text
    assert "#{" not in notices["seat"]["preview"]


def test_free_events_get_the_confirmation_right_away(world: World) -> None:
    camp, outbox = open_camp(world, price=0), Outbox()
    camp.approve()
    made = camp.apply()
    camp.send_all(outbox)
    assert sent(outbox) == [("event_paid", str(made["number"]))]


def test_approval_needs_the_gathering_and_supplies(world: World) -> None:
    camp: Camp = open_camp(world, gathering="")
    texts = {each["moment"]: each["text"] for each in camp.admin.get(f"{camp.path}/notices").json()["notices"]}
    assert camp.admin.post(f"{camp.path}/notices/approve", json=texts).status_code == 409


