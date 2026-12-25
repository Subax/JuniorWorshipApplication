from fastapi.testclient import TestClient

from conftest import World, enroll, picture


def add(client: TestClient, name: str, grade: int = 3, newcomer: bool = False) -> int:
    body = {"name": name, "grade": grade, "consent_signed_on": "2026-12-01", "newcomer": newcomer}
    return int(client.post("/api/students", json=body).json()["id"])


def test_swap_is_taken_by_exactly_one_teacher(world: World) -> None:
    clients = {name: world.client(name, role="teacher") for name in ("a", "b", "c")}
    duty = clients["a"].get("/api/duties").json()[0]
    owner = duty["teacher"].split()[0]
    others = [client for name, client in clients.items() if name != owner]
    path = f"/api/duties/{duty['held_on']}/{duty['kind']}"
    assert others[0].post(f"{path}/take").status_code == 409
    assert others[0].post(f"{path}/swap", json={"wanted": True}).status_code == 409
    assert clients[owner].post(f"{path}/swap", json={"wanted": True}).status_code == 200
    assert len(others[0].get("/api/today").json()["swaps"]) == 1
    assert [c.post(f"{path}/take").status_code for c in others] == [200, 409]


def test_teacher_can_withdraw_alert_consent(world: World) -> None:
    me = world.client()
    assert me.put("/api/me/alerts", json={"phone": "010-1234"}).status_code == 422
    me.put("/api/me/alerts", json={"phone": "01000000000"})
    assert me.get("/api/me/alerts").json() == {"phone": "01000000000"}
    me.put("/api/me/alerts", json={"phone": None})
    with world.pool.connection() as conn:
        assert conn.execute("select phone, alert_consent_on from teachers").fetchone() == {"phone": None, "alert_consent_on": None}


def test_new_teacher_shows_up_in_the_manitos_day(world: World) -> None:
    admin = world.client()
    body = {"login_id": "new", "name": "신입", "password": "virtual-password", "first_sunday": "2027-01-03"}
    new = admin.post("/api/teachers", json=body).json()["id"]
    assert [g["name"] for g in admin.get("/api/today").json()["greetings"]] == ["신입"]
    assert admin.post(f"/api/manittos/{new}/greeted").status_code == 200
    assert admin.get("/api/today").json()["greetings"] == []


def test_welcome_weeks_run_in_order_then_a_mate_is_connected(world: World) -> None:
    admin = world.client()
    friend, senior = add(admin, "새친구", newcomer=True), add(admin, "육학년", 6)
    path = f"/api/newcomers/{friend}"
    assert admin.post(f"{path}/weeks/2").status_code == 409
    assert admin.post(f"{path}/mate", json={"mate_id": senior}).status_code == 409
    for week in range(1, 5):
        assert admin.post(f"{path}/weeks/{week}").status_code == 200
    assert admin.post(f"{path}/weeks/5").status_code == 409
    assert admin.delete(f"{path}/weeks/4").status_code == 200
    admin.post(f"{path}/weeks/4")
    assert [m["name"] for m in admin.get("/api/newcomers").json()["mates"]] == ["육학년"]
    assert admin.post(f"{path}/mate", json={"mate_id": senior}).status_code == 200
    assert admin.get("/api/newcomers").json()["newcomers"] == []


def test_award_candidates(world: World) -> None:
    admin = world.client()
    always, late, once = add(admin, "개근"), add(admin, "지각"), add(admin, "한번")

    def mark(student: int, day: str, state: str, score: int | None = None) -> None:
        admin.put(f"/api/attendance/{student}", json={"held_on": day, "state": state})
        if score:
            admin.put(f"/api/attendance/{student}/attitude", json={"held_on": day, "score": score})

    for day in ("2026-12-06", "2026-12-13", "2026-12-20"):
        mark(always, day, "on_time", 2)
        mark(late, day, "late" if day == "2026-12-13" else "on_time", 3)
    mark(once, "2026-12-06", "on_time", 3)
    mark(once, "2026-12-16", "on_time")

    ballot = admin.get("/api/awards/2026-12").json()
    names = {kind: [p["name"] for p in people] for kind, people in ballot["candidates"].items()}
    assert ballot["sundays"] == 3
    assert names == {"perfect": ["개근", "지각"], "on_time": ["개근"], "attitude": ["지각", "개근"]}


def test_only_admin_decides_winners_and_can_change_them(world: World) -> None:
    admin, student = world.client(), None
    student = add(admin, "개근")
    body = {"winners": [{"kind": "perfect", "student_id": student}]}
    assert world.client("park", role="teacher").put("/api/awards/2026-12", json=body).status_code == 403
    for _ in range(2):
        assert admin.put("/api/awards/2026-12", json=body).status_code == 200
    assert [w["name"] for w in admin.get("/api/awards/2026-12").json()["winners"]] == ["개근"]
    admin.put("/api/awards/2026-12", json={"winners": []})
    assert admin.get("/api/awards/2026-12").json()["winners"] == []
    assert admin.get("/api/awards/2026-13").status_code == 422


def test_face_login_needs_its_own_consent(world: World) -> None:
    admin, tablet = world.client(), world.client("tablet", role="tablet")
    sky = enroll(admin, "하늘", 3, hair=0)

    def identify(*people: int) -> dict | None:
        photo = {"photo": ("f.jpg", picture(*people), "image/jpeg")}
        return tablet.post("/api/tablet/identify", files=photo).json()["student"]

    assert identify(0) is None
    admin.put(f"/api/students/{sky}/consents/face", json={"signed_on": "2026-12-01"})
    assert identify(0) == {"id": sky, "name": "하늘"}
    assert identify(1) is None
    assert identify() is None
    admin.delete(f"/api/students/{sky}/consents/photo")
    assert identify(0) == {"id": sky, "name": "하늘"}
    admin.delete(f"/api/students/{sky}/consents/face")
    assert admin.get("/api/students").json()[0]["faces"] == 0


def test_twins_are_sent_to_name_selection(world: World) -> None:
    admin = world.client()
    for name in ("하나", "두리"):
        student = enroll(admin, name, 3, hair=0)
        admin.put(f"/api/students/{student}/consents/face", json={"signed_on": "2026-12-01"})
    response = admin.post("/api/tablet/identify", files={"photo": ("f.jpg", picture(0), "image/jpeg")})
    assert response.json() == {"seen": "stranger", "student": None, "ticket": None}


def test_tablet_knows_why_it_did_not_recognise_anyone(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "하늘", 3, hair=0)
    admin.put(f"/api/students/{sky}/consents/face", json={"signed_on": "2026-12-01"})

    def seen(photo: bytes) -> str:
        return admin.post("/api/tablet/identify", files={"photo": ("f.jpg", photo, "image/jpeg")}).json()["seen"]

    assert seen(picture()) == "nobody"
    assert seen(picture(0)) == "student"
    assert seen(picture(1)) == "stranger"
    # 뒤에서 지나가는 친구는 등록된 학생이어도 인증하지 않는다.
    assert seen(picture(0, scale=0.5)) == "far"


def test_face_registration_explains_what_to_fix(world: World) -> None:
    admin = world.client()
    sky = enroll(admin, "하늘", 3, hair=0)

    def refusal(photo: bytes) -> str:
        response = admin.post(f"/api/students/{sky}/face", files={"photo": ("f.jpg", photo, "image/jpeg")})
        assert response.status_code == 422
        return str(response.json()["detail"])

    assert "찾지 못했습니다" in refusal(picture())
    assert "2명" in refusal(picture(0, 1))
    assert admin.get("/api/students").json()[0]["faces"] == 1


def test_faces_from_another_model_must_be_registered_again(world: World) -> None:
    admin = world.client()
    enroll(admin, "하늘", 3, hair=0)
    with world.pool.connection() as conn:
        conn.execute("update face_templates set model = 'yunet-sface'")
    assert admin.get("/api/students").json()[0]["faces"] == 0
