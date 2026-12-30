"""화면에서 바꾸는 교회 설정: 바로 반영되고, 기록이 남고, 이전 값으로 돌아간다."""

import io
from dataclasses import replace
from datetime import date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import colors, preferences
from app.alerts import AlertUnavailable, schedule, send_due
from app.config import BACKEND, load_church
from app.sources import KST
from conftest import World, enroll, picture
from event_help import open_camp


def put(admin: TestClient, key: str, value: Any, status: int = 200) -> Any:
    answer = admin.put(f"/api/settings/{key}", json=value)
    assert answer.status_code == status, answer.text
    return answer.json()


def photo(color: tuple[int, int, int], size: tuple[int, int] = (400, 300)) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "가상 카메라"
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "JPEG", exif=exif)
    return out.getvalue()


def upload(admin: TestClient, data: bytes, kind: str = "background") -> str:
    made = admin.post(f"/api/settings/pictures?kind={kind}", files={"photo": ("p.jpg", data, "image/jpeg")})
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def test_the_settings_file_is_the_starting_value(world: World) -> None:
    values = world.client().get("/api/settings").json()["values"]
    assert values["church"]["name"] == "뉴사운드교회"
    assert values["worship"] == {"starts_at": "11:00:00"}
    assert values["modules"] == {"on": []}
    assert set(values) == set(preferences.SECTIONS)
    # 저장한 값의 모양이 양식과 어긋나지 않는지 모든 항목으로 확인한다.
    church = load_church(BACKEND / "church.toml")
    with world.pool.connection() as conn:
        for key, value in preferences.values(church).items():
            assert preferences.check(conn, church, key, value) == value


def test_a_change_reaches_every_server_without_a_restart(world: World) -> None:
    admin, visitor, guardian = world.client(), world.visitor(), world.guardian()
    put(admin, "church", {"name": "가상교회", "ministry": "어린이부"})
    for client in (visitor, guardian):
        assert client.get("/api/church").json()["name"] == "가상교회"
    assert "어린이부" in str(admin.get("/api/textbook").json())
    put(admin, "grades", {"min": 1, "max": 3})
    assert admin.post("/api/students", json={"name": "가상 하늘", "grade": 4, "consent_signed_on": "2026-12-01"}).status_code == 422


def test_every_change_is_recorded_and_can_be_undone(world: World) -> None:
    admin = world.client()
    put(admin, "absence", {"weeks": 3})
    put(admin, "absence", {"weeks": 4})
    put(admin, "absence", {"weeks": 4})  # 같은 값은 기록하지 않는다.
    second, first = admin.get("/api/settings/changes?key=absence").json()
    assert (second["before"], second["after"], second["teacher"]) == ({"weeks": 3}, {"weeks": 4}, "admin 선생님")
    admin.post(f"/api/settings/changes/{second['id']}/undo")
    assert admin.get("/api/settings").json()["values"]["absence"] == {"weeks": 3}
    admin.post(f"/api/settings/changes/{first['id']}/undo")
    assert admin.get("/api/settings").json()["values"]["absence"] == {"weeks": 2}
    assert len(admin.get("/api/settings/changes").json()) == 4


def test_only_admins_reach_the_settings(world: World) -> None:
    teacher = world.client("park", "teacher")
    assert teacher.get("/api/settings").status_code == 403
    assert teacher.put("/api/settings/absence", json={"weeks": 3}).status_code == 403
    assert teacher.get("/api/connections").status_code == 403
    assert teacher.get("/api/settings/export").status_code == 403


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("grades", {"min": 5, "max": 2}), ("worship", {"starts_at": "25:00"}), ("modules", {"on": ["모름"]}), ("absence", {"weeks": 0}),
        ("faces", {"auto": 0.3, "ask": 0.5, "margin": 0.1, "near": 0.1, "template_days": 365}), ("theme", {"main": "green"}),
        ("church", {"name": " ", "ministry": "부서"}), ("textbook", {"weeks": []}), ("talents", {"presets": [{"reason": "출석", "amount": 0}]}),
        ("talents", {"presets": [], "amounts": [0]}), ("talents", {"presets": [], "amounts": []}),
        ("awards", {"kinds": []}), ("church", {"name": "교회", "ministry": "부서", "logo": "없는사진"}), ("absence", 3),
    ],
)
def test_values_outside_the_rules_are_refused(world: World, key: str, value: Any) -> None:
    admin = world.client()
    assert isinstance(put(admin, key, value, 422)["detail"], str)
    assert admin.get("/api/settings/changes").json() == []
    put(admin, "없는설정", {}, 404)


@pytest.mark.parametrize("main", ["#5BC55B", "#3366CC", "#FFD400", "#FF6F61", "#FFFFFF", "#8E8E8E"])
def test_text_stays_readable_on_any_accepted_color(world: World, main: str) -> None:
    preview = world.client().post("/api/settings/theme/preview", json={"main": main})
    if preview.status_code == 422:
        assert "밝은 색" in preview.json()["detail"]
        assert colors.contrast("#000000", main) < 6
        return
    theme = preview.json()
    for text, back in (("ink", "main"), ("ink", "paper"), ("button", "paper")):
        assert colors.contrast(theme[text], theme[back]) >= 4.5
    assert colors.contrast(theme["button"], "#FFFFFF") >= 4.5


def test_a_dark_color_is_refused_and_a_preview_saves_nothing(world: World) -> None:
    admin = world.client()
    assert admin.post("/api/settings/theme/preview", json={"main": "#202020"}).status_code == 422
    unreadable = {"main": "#5BC55B", "ink": "#5BC55A", "button": "#1E7B34", "paper": "#F3FAF2"}
    assert admin.post("/api/settings/theme/preview", json=unreadable).status_code == 422
    assert admin.post("/api/settings/theme/preview", json={"main": "#FFD400"}).status_code == 200
    assert admin.get("/api/church").json()["theme"]["main"] == "#5BC55B"


def test_backgrounds_follow_their_dates_and_cover_dark_photos(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.church_info.today", lambda: date(2026, 12, 23))
    admin = world.client()
    dark, light = upload(admin, photo((10, 10, 10))), upload(admin, photo((250, 250, 250)))
    put(admin, "backgrounds", {"items": [
        {"picture": light, "places": ["home", "login"]},
        {"picture": dark, "places": ["home"], "starts_on": "2026-12-20", "ends_on": "2026-12-25"},
        {"picture": dark, "places": ["tablet"], "starts_on": "2027-01-01"},
    ]})
    shown = admin.get("/api/church").json()["backgrounds"]
    # 로그인하기 전에는 로그인 화면의 배경만 보인다.
    visitor = world.visitor()
    assert visitor.get("/api/church").json()["backgrounds"] == {"tablet": None, "login": shown["login"], "home": None}
    assert [visitor.get(f"/api/church/pictures/{picture}").status_code for picture in (light, dark)] == [200, 404]
    outside = world.guardian()
    assert outside.get("/api/church").json()["backgrounds"] == {"tablet": None, "login": None, "home": None}
    assert outside.get(f"/api/church/pictures/{light}").status_code == 404
    put(admin, "church", {"name": "교회", "ministry": "부서", "logo": light})
    assert outside.get(f"/api/church/pictures/{light}").status_code == 200
    assert (shown["home"]["url"].split("/")[-1], shown["login"]["url"].split("/")[-1], shown["tablet"]) == (dark, light, None)
    assert shown["login"]["veil"] == 0 and shown["home"]["veil"] > 0.4
    theme = world.settings.church.theme
    assert colors.contrast(theme.ink, colors.mix(theme.paper, "#0A0A0A", shown["home"]["veil"])) >= 4.5
    monkeypatch.setattr("app.church_info.today", lambda: date(2026, 12, 26))
    assert admin.get("/api/church").json()["backgrounds"]["home"]["url"].endswith(light)


def test_pictures_lose_their_camera_information(world: World) -> None:
    admin = world.client()
    saved = admin.get(f"/api/church/pictures/{upload(admin, photo((9, 99, 9)))}")
    assert saved.headers["content-type"] == "image/jpeg"
    assert not Image.open(io.BytesIO(saved.content)).getexif()
    logo = Image.new("RGBA", (900, 300), (0, 0, 0, 0))
    out = io.BytesIO()
    logo.save(out, "PNG")
    kept = Image.open(io.BytesIO(admin.get(f"/api/church/pictures/{upload(admin, out.getvalue(), 'logo')}").content))
    assert (kept.mode, kept.size) == ("RGBA", (512, 171))
    assert admin.post("/api/settings/pictures?kind=logo", files={"photo": ("x", b"x", "image/png")}).status_code == 422


def test_changed_alert_text_waits_for_approval_and_the_old_one_keeps_working(world: World) -> None:
    admin = world.client()
    alerts = admin.get("/api/settings").json()["values"]["alerts"]
    assert admin.get("/api/settings").json()["alert_states"]["duty"] == "미등록"
    admin.post("/api/settings/alerts/duty/approve", json={"template_id": "KA1"})
    assert admin.get("/api/settings").json()["alert_states"]["duty"] == "승인"

    texts = {**alerts["texts"], "duty": "#{이름} 선생님, #{순서} 순서입니다."}
    # 승인 상태는 화면에서 보낸 값으로 바꿀 수 없다.
    put(admin, "alerts", {**alerts, "texts": texts, "approved": {"duty": {"template_id": "X", "text": texts["duty"]}}})
    assert admin.get("/api/settings").json()["alert_states"]["duty"] == "승인 대기"
    with world.pool.connection() as conn:
        assert preferences.current(conn, world.settings.church).alerts.templates["duty"] == "KA1"
    admin.post("/api/settings/alerts/duty/approve", json={"template_id": "KA2"})
    assert admin.get("/api/settings").json()["alert_states"]["duty"] == "승인"
    put(admin, "alerts", {**alerts, "texts": {**texts, "duty": "#{학생} 안녕"}}, 422)


def test_the_worker_uses_the_current_face_limits(world: World) -> None:
    admin = world.client()
    for name in ("하나", "두리"):
        enroll(admin, name, 3, hair=5)
    world.drive.put("261220", "a", picture(5))
    world.sync()
    assert len(admin.get("/api/review").json()) == 1
    # 쌍둥이를 구분하는 점수 차이 기준을 없애면 묻지 않고 자동으로 분류한다.
    put(admin, "faces", {"auto": 0.5, "ask": 0.363, "margin": 0, "near": 0.12, "template_days": 365})
    admin.post("/api/faces/rescan")
    world.sync()
    assert admin.get("/api/review").json() == []


def test_awards_can_be_added_but_not_lost(world: World) -> None:
    admin = world.client()
    student = admin.post("/api/students", json={"name": "가상 하늘", "grade": 3, "consent_signed_on": "2026-12-01"}).json()["id"]
    kinds = admin.get("/api/settings").json()["values"]["awards"]["kinds"]
    added = [*kinds[:2], {**kinds[2], "used": False}, {"id": "kind-heart", "name": "친절상", "rule": "choice", "used": True}]
    put(admin, "awards", {"kinds": added})
    ballot = admin.get("/api/awards/2026-12").json()
    assert [kind["id"] for kind in ballot["kinds"]] == ["perfect", "on_time", "kind-heart"]
    winners = {"winners": [{"kind": "kind-heart", "student_id": student}]}
    assert admin.put("/api/awards/2026-12", json=winners).status_code == 200
    assert admin.put("/api/awards/2026-12", json={"winners": [{"kind": "x", "student_id": student}]}).status_code == 422
    put(admin, "awards", {"kinds": kinds}, 409)


def test_presets_reach_teachers(world: World) -> None:
    put(world.client(), "talents", {"presets": [{"reason": "출석", "amount": 2}]})
    assert world.client("park", "teacher").get("/api/talents").json()["presets"] == [{"reason": "출석", "amount": 2}]


def test_the_amount_buttons_come_from_the_church_file_until_changed(world: World) -> None:
    admin = world.client()

    def amounts() -> Any:
        return admin.get("/api/talents").json()["amounts"]

    assert amounts() == [5, 10, 20, 30, 40, 50]
    # 버튼이 생기기 전에 저장한 설정에는 개수가 없다.
    with world.pool.connection() as conn:
        conn.execute("""insert into church_settings values ('talents', '{"presets": [{"reason": "출석", "amount": 2}]}')""")
    assert amounts() == [5, 10, 20, 30, 40, 50]
    assert admin.get("/api/settings").json()["values"]["talents"]["amounts"] == [5, 10, 20, 30, 40, 50]
    put(admin, "talents", {"presets": [], "amounts": [100, 3, 3]})
    assert amounts() == [3, 100]


def test_receipts_use_the_kinds_of_this_church(world: World) -> None:
    camp = open_camp(world)
    admin, path = camp.admin, f"{camp.path}/receipts"
    spent = {"spent_on": "2026-12-01", "amount": 9000, "kind": "대관료"}
    assert admin.post(path, data=spent).status_code == 422
    put(admin, "choices", {"records": ["일상"], "receipts": ["대관료", "기타"]})
    receipt = admin.post(path, data=spent).json()["id"]
    put(admin, "choices", {"records": ["일상"], "receipts": ["식비", "기타"]})
    # 목록에서 뺀 분류의 영수증도 금액을 고칠 수 있다.
    assert admin.put(f"{path}/{receipt}", json={**spent, "amount": 8000}).status_code == 200
    assert admin.get(path).json()["kinds"] == ["식비", "기타"]
    assert admin.put(f"{path}/{receipt}", json={**spent, "kind": "숙소"}).status_code == 422
    put(admin, "choices", {"records": ["일상"], "receipts": ["식비"]}, 422)
    blank = admin.put("/api/settings/choices", json={"records": ["일상", " "], "receipts": ["기타"]})
    assert (blank.status_code, blank.json()["detail"]) == (422, "비어 있는 칸이 있습니다. 이름을 입력하거나 삭제해 주세요.")


def test_a_bundle_moves_settings_to_another_church(world: World) -> None:
    admin = world.client()
    admin.post("/api/students", json={"name": "가상 하늘", "grade": 3, "consent_signed_on": "2026-12-01"})
    admin.put("/api/connections/gemini", json={"values": {"gemini_key": "virtual-gemini-key-1234"}})
    background = upload(admin, photo((200, 230, 200)))
    put(admin, "backgrounds", {"items": [{"picture": background, "places": ["login"]}]})
    put(admin, "church", {"name": "가상교회", "ministry": "어린이부"})
    alerts = admin.get("/api/settings").json()["values"]["alerts"]
    put(admin, "alerts", {**alerts, "sender_phone": "0212345678", "channel_id": "PF-secret"})
    admin.post("/api/child-fields", json={"name": "학교", "kind": "text"})
    exported = admin.get("/api/settings/export")
    for private in ("가상 하늘", "gemini", "1234", "0212345678", "PF-secret"):
        assert private not in exported.text.replace(background, "").split('"pictures"')[0]

    with world.pool.connection() as conn:
        conn.execute("truncate church_settings, setting_changes, church_pictures, child_fields")
    body = {"bundle": exported.json()}
    preview = admin.post("/api/settings/import", json=body).json()
    assert {change["key"] for change in preview["changes"]} == {"church", "backgrounds", "child_fields"}
    assert admin.get("/api/settings/changes").json() == [] and admin.get("/api/child-fields").json() == []
    assert admin.get("/api/church").json()["name"] == "뉴사운드교회"

    assert admin.post("/api/settings/import", json={**body, "apply": True}).json()["applied"]
    assert admin.get("/api/church").json()["backgrounds"]["login"]["url"].endswith(background)
    assert admin.post("/api/settings/import", json=body).json()["changes"] == []
    assert admin.post("/api/settings/import", json={"bundle": {"format": "x"}}).status_code == 422


def test_a_broken_bundle_changes_nothing(world: World) -> None:
    admin = world.client()
    bundle = {"format": "jw-settings/1", "settings": {"church": {"name": "가상교회", "ministry": "부서"}, "absence": {"weeks": 99}}}
    assert admin.post("/api/settings/import", json={"bundle": bundle, "apply": True}).status_code == 422
    assert admin.get("/api/church").json()["name"] == "뉴사운드교회"


def test_lost_alert_connection_shows_up_and_disappears_by_itself(world: World) -> None:
    admin = world.client()
    admin.put("/api/me/alerts", json={"phone": "01000000000"})
    now = datetime(2026, 12, 23, 12, tzinfo=KST)

    class Company:
        down = True

        def send(self, phone: str, template: str, variables: dict[str, str]) -> None:
            if self.down:
                raise AlertUnavailable("연결 실패")

    with world.pool.connection() as conn:
        schedule(conn, "a", 1, "duty", {}, now)
    company = Company()
    send_due(world.pool, company, now)
    assert [todo["title"] for todo in admin.get("/api/today").json()["todos"]] == ["카톡 알림 발송 업체에 연결되지 않습니다"]
    company.down = False
    send_due(world.pool, company, now)
    assert admin.get("/api/todos").json() == []


def test_lost_drive_connection_disappears_after_the_next_sync(world: World) -> None:
    admin = world.client()
    world.drive.offline = True
    world.sync()
    assert len(admin.get("/api/todos").json()) == 1
    world.drive.offline = False
    world.sync()
    assert admin.get("/api/todos").json() == []


def test_only_known_updater_addresses_are_passed_on(world: World) -> None:
    world.settings = replace(world.settings, updater_port=1)  # 이 컴퓨터에 켜 둔 진짜 도우미에 묻지 않는다.
    admin = world.client()
    assert admin.get("/maintenance/status").status_code == 503
    for path in ("..%2fapi", "status/..%2f..%2fx", "unknown"):
        assert admin.get(f"/maintenance/{path}").status_code == 404
