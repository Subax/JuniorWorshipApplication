"""가상 명단과 가상 사진으로 앱을 채운다: python -m demo.seed

교사 가상 계정으로 바로 들어가 볼 수 있다. FACE_ENGINE=opencv이면 가상 학생의 얼굴은 비워 두고 직접 등록한다. 운영 서버에서는 사용하지 않는다.
"""

import io
import os
import random
from datetime import date, datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw

from app import church_pictures, preferences, students, teachers, todos
from app.attendance import correct
from app.auth import Teacher, add_teacher
from app.awards import set_attitude
from app.children import NewRecord, add_record, set_field
from app.config import Church, settings_from_env
from app.db import Conn, migrate, open_pool
from app.faces import EmbeddingCipher, open_engine
from app.images import PhotoStore, pixels
from app.links import LiveLinks
from app.sources import KST
from app.sync import PhotoSync
from demo.faces import HAIR, DemoEngine, draw_person

# (이름, 1학년이던 해, 머리색 번호). 하나와 두리는 같은 머리색의 쌍둥이.
STUDENTS = [
    ("가상 하늘", 2024, 0), ("가상 바다", 2022, 1), ("가상 새벽", 2026, 2), ("가상 노을", 2021, 3),
    ("가상 이슬", 2025, 4), ("가상 하나", 2023, 5), ("가상 두리", 2023, 5),
]
STRANGER = 6
ACTIVITIES = ["251224_달란트시장", "261206", "261213", "261220", "261219_성탄 준비", "261223_달란트시장"]
SUNDAYS = [date(2026, 12, 6), date(2026, 12, 13), date(2026, 12, 20)]
BACKDROPS = [(196, 232, 240), (250, 236, 190), (214, 238, 206), (246, 214, 222)]


def group_photo(rng: random.Random, people: list[int]) -> Image.Image:
    canvas = Image.new("RGB", rng.choice([(1600, 1200), (1200, 1500)]), rng.choice(BACKDROPS))
    width, height = canvas.size
    pen = ImageDraw.Draw(canvas)
    pen.rectangle((0, height * 7 // 10, width, height), fill=(170, 200, 150))
    radius = min(width // (len(people) * 3), 170)
    for slot, person in enumerate(people):
        x = width * (2 * slot + 1) // (2 * len(people))
        draw_person(canvas, (x, height // 2 + rng.randint(-60, 60)), radius, HAIR[person])
    return canvas


def fill_drive(root: Path) -> None:
    rng = random.Random(7)
    for folder in ACTIVITIES:
        (root / folder).mkdir(parents=True, exist_ok=True)
        for number in range(rng.randint(4, 8)):
            people = rng.sample([hair for _, _, hair in STUDENTS[:6]] + [STRANGER], rng.randint(1, 4))
            teacher = rng.choice(["김가상", "이가상", "박가상"])
            path = root / folder / f"{teacher}__사진{number + 1}.jpg"
            group_photo(rng, people).save(path, quality=90)
            taken = datetime.strptime(folder[:6], "%y%m%d").replace(hour=11, minute=number, tzinfo=KST).timestamp()
            os.utime(path, (taken, taken))
    (root / "수련회 사진").mkdir(exist_ok=True)
    (root / "261220" / "찬양 영상.mp4").touch()


def add_accounts(conn: Conn) -> None:
    """인터넷에 공개하는 데모는 DEMO_PASSWORD로 비밀번호를 바꾼다."""
    password = os.environ.get("DEMO_PASSWORD", "demo-password")
    add_teacher(conn, "demo", "김가상", password, "admin", None)
    for number, teacher in enumerate(("이가상", "박가상"), start=2):
        add_teacher(conn, f"demo{number}", teacher, password, "teacher", None)
    add_teacher(conn, "tablet", "학생용 태블릿", password, "tablet", None)


def write_documents(conn: Conn) -> None:
    """가상 반 두 개와 아이 문서. 이가상 선생님은 1반만 열 수 있다."""
    teachers = {row["name"]: Teacher(row["id"], row["name"], row["role"]) for row in conn.execute("select id, name, role from teachers")}
    ids = {row["name"]: row["id"] for row in conn.execute("select id, name from students")}
    for name, teacher, members in (("1반", "이가상", STUDENTS[:4]), ("2반", "박가상", STUDENTS[4:])):
        room = conn.execute("insert into classes (name) values (%s) returning id", (name,)).fetchone()
        assert room is not None
        conn.execute("insert into class_teachers values (%s, %s)", (room["id"], teachers[teacher].id))
        conn.execute("update students set class_id = %s where name = any(%s)", (room["id"], [member[0] for member in members]))
    child, author = ids["가상 노을"], teachers["이가상"]
    for path, value in (
        ("basic/birthday", "2015-05-14"), ("basic/guardian", "어머니"), ("basic/phone", "010-0000-1001"),
        ("basic/siblings", "동생 1명"), ("basic/likes", "그림 그리기"), ("safety/allergies", ["땅콩"]),
        ("safety/going_home", "어머니와 함께"), ("faith/first_visit", "2025-03-09"), ("faith/baptism", "유아 세례"),
        ("faith/memorized", "시편 23편까지"),
    ):
        section, field = path.split("/")
        set_field(conn, child, section, field, None, value, author)
    for record in (
        NewRecord(type="일상", date=date(2026, 12, 6), text="새로 온 친구에게 먼저 인사함"),
        NewRecord(type="심방", date=date(2026, 12, 20), text="2월에 이사 예정", next="2월 말에 이사 날짜 확인"),
    ):
        add_record(conn, child, record, author)
    set_field(conn, ids["가상 하늘"], "safety", "allergies", None, [], author)


def fill_settings(conn: Conn, church: Church) -> None:
    """설정 화면을 볼 수 있는 가상 자료: 역할, 추가한 칸, 배경 사진, 합칠 학생, 보관한 학생, 확인할 일."""
    ids = {row["login_id"]: row["id"] for row in conn.execute("select id, login_id from teachers")}
    admin = ids["demo"]
    teachers.set_roles(conn, ids["demo2"], ["homeroom", "pastor"])
    teachers.set_roles(conn, ids["demo3"], ["homeroom", "events", "broadcast"])
    conn.execute(
        """insert into child_fields (name, kind, choices) values
           ('다니는 학교', 'text', '{}'), ('차량 이용', 'choice', '{이용함,이용하지 않음}')"""
    )
    shapes = Image.new("RGB", (1600, 1000), (214, 238, 206))
    ImageDraw.Draw(shapes).ellipse((900, 300, 1500, 900), fill=(150, 205, 150))
    photo = io.BytesIO()
    shapes.save(photo, "JPEG")
    picture = church_pictures.add(conn, photo.getvalue(), "background")
    preferences.save(conn, church, "backgrounds", {"items": [{"picture": picture, "places": ["login", "home"]}]}, admin)
    preferences.save(
        conn, church, "talents", {"presets": [{"reason": "말씀 암송", "amount": 5}, {"reason": "친구 초대", "amount": 10}]}, admin
    )
    for row in conn.execute(
        """insert into students (name, first_grade_year, consent_signed_on)
           values ('가상 하늘이', 2024, %(on)s), ('가상 별빛', 2024, %(on)s) returning id, name""",
        {"on": SUNDAYS[0]},
    ).fetchall():
        correct(conn, row["id"], SUNDAYS[1], "on_time")
        if row["name"] == "가상 별빛":
            students.archive(conn, [row["id"]])
    todos.add(conn, "demo:connections", "연결", "카카오 채널이 연결되지 않았습니다", "#/connections", "admin")


def main() -> None:
    settings = settings_from_env()
    assert settings.photo_source == "demo" and settings.face_engine != "off", "데모 설정에서만 실행합니다"
    engine = open_engine(settings)
    assert engine is not None
    church = settings.church
    cipher = EmbeddingCipher(settings.face_key)
    fill_drive(settings.demo_drive_dir)
    today = date.today()
    with open_pool(settings.database_url) as pool:
        with pool.connection() as conn:
            migrate(conn)
            add_accounts(conn)
            for name, first_year, hair in STUDENTS:
                row = conn.execute(
                    "insert into students (name, first_grade_year, consent_signed_on) values (%s, %s, %s) returning id",
                    (name, first_year, today),
                ).fetchone()
                assert row is not None
                conn.execute("insert into photo_consents values (%s, %s)", (row["id"], today))
                conn.execute("insert into face_login_consents values (%s, %s)", (row["id"], today))
                for sunday in SUNDAYS:
                    if first_year != 2025 or sunday.day != 13:
                        correct(conn, row["id"], sunday, "late" if first_year == 2023 else "on_time")
                        set_attitude(conn, row["id"], sunday, 1 + row["id"] % 3, 1)
                if engine.name != DemoEngine.name:
                    continue  # 실제 얼굴 모델은 그림을 얼굴로 보지 않는다.
                [face] = engine.find(pixels(group_photo(random.Random(1), [hair])))
                conn.execute(
                    "insert into face.templates (student_id, model, embedding, expires_on) values (%s, %s, %s, %s)",
                    (row["id"], engine.name, cipher.seal(face.embedding), today + timedelta(days=365)),
                )
            conn.execute("insert into newcomers (student_id, since) select id, %s from students where name = '가상 새벽'", (today,))
            write_documents(conn)
            fill_settings(conn, church)
        store = PhotoStore(settings.data_dir, church.view_px, church.thumb_px)
        PhotoSync(pool, LiveLinks(settings).photos, engine, store, cipher, church).run_once(today)


if __name__ == "__main__":
    main()
