"""가상 명단과 가상 사진으로 앱을 채운다: python -m demo.seed

교사 가상 계정으로 바로 들어가 볼 수 있다. FACE_ENGINE=opencv이면 가상 학생의 얼굴은 비워 두고 직접 등록한다. 운영 서버에서는 사용하지 않는다.
"""

import io
import json
import os
import random
import secrets
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import get_args

from openpyxl import Workbook
from PIL import Image, ImageDraw

from app import (
    alert_kinds, bank_phones, captions, care, church_pictures, cover, deposits, discussions, event_costs, event_meals, event_points, event_reviews,
    event_rooms, ideas, intake, letters, orders, plan, preferences, safety, signups, sound, students, studio, teachers, todos, wiki,
    wiki_draft, wiki_facts,
)
from app.alert_kinds import KindForm
from app.attendance import correct
from app.auth import Teacher, add_teacher
from app.awards import set_attitude
from app.children import NewRecord, add_record, set_field
from app.config import Church, settings_from_env
from app.db import Conn, Row, migrate, open_pool
from app.faces import EmbeddingCipher, open_engine
from app.images import PhotoStore, pixels
from app.folders import upcoming_sunday
from app.links import LiveLinks
from app.sources import KST
from app.sync import PhotoSync
from demo.faces import HAIR, DemoEngine, draw_person
from demo.try_ai import SAMPLES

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


def simple_pdf(lines: list[str]) -> bytes:
    """한글 한 쪽짜리 PDF. 글꼴은 넣지 않고 여는 기기의 한글 글꼴을 쓴다."""
    text = "".join(f"<{line.encode('utf-16-be').hex()}> Tj T*\n" for line in lines)
    stream = f"BT /F1 18 Tf 60 760 Td 34 TL\n{text}ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type0 /BaseFont /HYGoThic-Medium /Encoding /UniKS-UTF16-H /DescendantFonts [6 0 R] >>",
        b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /HYGoThic-Medium /DW 1000 /FontDescriptor 7 0 R"
        b" /CIDSystemInfo << /Registry (Adobe) /Ordering (Korea1) /Supplement 1 >> >>",
        b"<< /Type /FontDescriptor /FontName /HYGoThic-Medium /Flags 4 /FontBBox [0 -120 1000 880] /ItalicAngle 0"
        b" /Ascent 880 /Descent -120 /CapHeight 700 /StemV 80 >>",
    ]
    out, places = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % place for place in places)
    out += b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(out)


def budget_sheet() -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "결산"
    sheet.append(["항목", "예산", "쓴 돈", "남은 돈"])
    costs = [("간식", 150_000, 148_000), ("사진 종이", 90_000, 84_000), ("만들기 재료", 80_000, 71_000), ("책과 문구", 100_000, 89_000)]
    for name, budget, spent in [*costs, ("합계", sum(c[1] for c in costs), sum(c[2] for c in costs))]:
        sheet.append([name, budget, spent, budget - spent])
    for row in sheet.iter_rows(min_row=2, min_col=2):
        for cell in row:
            cell.number_format = "#,##0"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def fill_documents(root: Path) -> None:
    """행사 문서 폴더의 견본. 파일 종류마다 하나 이상 있다."""
    shop = Image.new("RGB", (1200, 800), BACKDROPS[1])
    pen = ImageDraw.Draw(shop)
    for left in (80, 460, 840):
        pen.rectangle((left, 300, left + 280, 620), fill=(150, 205, 150), outline=(20, 53, 26), width=6)
    photo = io.BytesIO()
    shop.save(photo, "JPEG")
    market, camp = "261223_달란트시장", "270122_겨울캠프"
    for path, data, day in (
        (f"{market}/달란트시장 결산.gsheet", budget_sheet(), 26),
        (f"{market}/가게 배치 사진.jpg", photo.getvalue(), 23),
        (f"{market}/달란트시장 운영 계획.gdoc", simple_pdf(["달란트시장 운영 계획", "1. 가게 네 곳을 준비합니다.", "2. 1부 예배 뒤에 문을 엽니다."]), 22),
        (f"{camp}/겨울캠프 순서 초안.gdoc", simple_pdf(["겨울캠프 순서 초안", "첫째 날: 도착, 여는 예배", "둘째 날: 조별 활동, 저녁 모임"]), 28),
        (f"{camp}/겨울캠프 안내.gslides", simple_pdf(["겨울캠프 안내", "가상 자료입니다."]), 21),
        (f"{camp}/푸른숲 수련원 안내문.pdf", simple_pdf(["푸른숲 수련원 안내문", "가상 수련원입니다."]), 14),
        ("공용 양식/협조 요청 공문.hwp", b"virtual hwp file", 10),
    ):
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        saved = datetime(2026, 12, day, 15, tzinfo=KST).timestamp()
        os.utime(file, (saved, saved))


def fill_discussions(conn: Conn, now: datetime) -> None:
    """단계가 다른 토론 세 개: 아이디어 작성, 아이디어 투표, 해 볼 일 등록 완료."""
    team = [
        Teacher(row["id"], row["name"], row["role"])
        for row in conn.execute("select id, name, role from teachers where role <> 'tablet' order by id limit 3")
    ]
    host, decider = team[0], team[1]

    def begin(question: str, limits: list[str], mode: discussions.Mode, texts: list[str]) -> int:
        talk_id = discussions.add(conn, host, question, limits, mode, decider.id, [])
        discussions.go_on(conn, at(talk_id), now)
        for number, text in enumerate(texts):
            discussions.write(conn, at(talk_id), team[number % 3], text)
        return talk_id

    def at(talk_id: int) -> Row:
        talk = discussions.open_talk(conn, talk_id, now)
        assert talk is not None
        return talk

    def to_voting(talk_id: int) -> None:
        for me in team:
            discussions.finish_writing(conn, at(talk_id), me, True, now)
        replies = ["조별로 나누면 준비가 쉬워집니다", "1학년도 할 수 있는 방법이 필요합니다", "작년에 남은 재료를 쓸 수 있습니다"]
        for me in team:
            discussions.draw(conn, at(talk_id), me)
        for number, me in enumerate(team):
            for card in discussions.cards(conn, at(talk_id), me):
                if not card["mine"]:
                    discussions.reply(conn, at(talk_id), me, card["id"], replies[number])
        while at(talk_id)["stage"] == discussions.REPLY:  # 무작위 배달에서 빠진 카드가 있으면 한 번 더 받는다.
            for number, me in enumerate(team):
                if at(talk_id)["stage"] == discussions.REPLY:
                    discussions.draw(conn, at(talk_id), me)
                    for card in discussions.cards(conn, at(talk_id), me):
                        if not card["mine"] and not any(reply["mine"] for reply in card["replies"]):
                            discussions.reply(conn, at(talk_id), me, card["id"], replies[number])
        assert at(talk_id)["stage"] == discussions.VOTE

    begin(
        "겨울캠프 둘째 날 저녁, 처음 만난 아이들이 어떻게 친해질까요?", ["저녁 8시 전에 마침", "실내에서 진행"], "days",
        ["밤에 별 보며 짝꿍이랑 걷기", "서로 이름으로 노래 만들기", "조별로 간식 만들기", "모르는 친구에게 질문 카드 뽑기"],
    )
    voting = begin(
        "새 친구가 첫 주에 편하게 앉으려면 무엇이 필요할까요?", ["예배 시간은 그대로"], "days",
        ["짝꿍이 입구에서 기다리기", "이름표에 좋아하는 것 적기", "자리에 환영 쪽지 두기", "짝꿍이 자리까지 안내하기", "새 친구 소개 노래"],
    )
    to_voting(voting)
    found = ideas.ideas(conn, at(voting), host)
    ideas.vote(conn, at(voting), host, [found[0]["id"], found[1]["id"]])
    ideas.place(conn, at(voting), found[0]["id"], 80, 60)

    finished = begin(
        "달란트시장 줄을 어떻게 줄일까요?", ["예산 30만 원"], "meeting",
        ["학년별로 시간 나누기", "가게마다 번호표 나누기", "줄 서는 동안 할 놀이 준비"],
    )
    to_voting(finished)
    by_text = {card["text"]: card["idea"] for card in discussions.cards(conn, at(finished), host)}
    first, second = by_text["학년별로 시간 나누기"], by_text["가게마다 번호표 나누기"]
    for me in team:
        ideas.vote(conn, at(finished), me, [first] if me is decider else [first, second])
    ideas.close_voting(conn, at(finished), now)
    ideas.worry(conn, at(finished), team[2], first, "늦게 온 학년은 물건이 부족할 수 있음")
    ideas.decide(conn, at(finished), decider, second, "학년을 나누면 형제가 함께 다니기 어려움", now)
    ideas.plan(conn, at(finished), "가게 한 곳에서 번호표를 먼저 써 보기", team[2].id, now.date() + timedelta(days=10), "기다린 시간이 5분보다 짧은지")
    # 데모를 며칠 뒤에 열어도 단계가 그대로 보이게 한다.
    conn.execute("update discussions set due_at = %s where stage < %s", (now + timedelta(days=60), discussions.PLAN))


def phone_of(name: str) -> str:
    """가정마다 다른 가상 번호. 한 번호로는 신청을 여섯 건까지만 할 수 있다."""
    return f"0100000{1001 + [each for each, *_ in STUDENTS].index(name) if name != '가상 은하' else 1100}"


def fill_orders(conn: Conn, base: Church, now: datetime) -> None:
    """QT책 세 호: 전달까지 끝난 지난 호, 받는 중인 이번 호, 초안. 이번 호에 신청, 입금, 안내의 모든 상태가 있다."""
    row = conn.execute("select id, name, role from teachers where login_id = 'demo'").fetchone()
    assert row is not None
    me, today = Teacher(row["id"], row["name"], row["role"]), now.date()
    account = {"bank": "가상은행", "number": "000-00-000000", "holder": "가상교회", "keep_days": 90, "auto_send": True}
    preferences.save(conn, preferences.current(conn, base), "orders", account, me.id)
    church = preferences.current(conn, base)
    # 승인된 문구가 있는 교회처럼 만들어야 보낼 편지함이 채워진다. 설정에는 저장하지 않는다.
    church = replace(church, alerts=replace(church.alerts, templates={"order_received": "가상", "order_paid": "가상"}))

    def begin(name: str, price: int) -> int:
        offer_id = orders.add_offer(conn, name, price, today + timedelta(days=10), "책은 주일 예배 뒤에 나누어 드립니다.", me)
        orders.open_offer(conn, offer_id, church)
        return offer_id

    def apply(offer_id: int, name: str, grade: int, quantity: int = 1) -> Row:
        found, token = orders.offer(conn, offer_id), secrets.token_urlsafe(24)
        made = intake.submit(conn, found, token, name, grade, phone_of(name), quantity)
        intake.collect(conn, church)
        return made

    def pay(payer: str, amount: int, minutes: int) -> int:
        at = now.replace(second=0, microsecond=0) + timedelta(minutes=minutes)
        orders.hold(conn)
        deposits.record_alert(conn, church, secrets.token_bytes(32), at, amount, payer)
        newest = conn.execute("select max(id) as id from personal.deposits").fetchone()
        assert newest is not None
        return int(newest["id"])

    def grade_of(first_year: int) -> int:
        return today.year - first_year + 1

    members = [(name, grade_of(year)) for name, year, _ in STUDENTS]
    last = begin("가상 QT책 지난 호", 11_000)
    for number, (name, grade) in enumerate(members[:4]):
        made = apply(last, name, grade)
        pay(deposits.deposit_name(name, made["number"]), made["amount"], number * 20)
        orders.hand_over(conn, made["number"], True, me)
    orders.accept_suggestions(conn, last)
    conn.execute("update letters set state = 'sent', sent_at = now()")
    conn.execute("update orders set ordered_at = ordered_at - interval '50 days', handed_at = handed_at - interval '30 days'")
    conn.execute("update personal.deposits set paid_at = paid_at - interval '50 days'")
    conn.execute(
        "update offers set opened_at = opened_at - interval '60 days', closes_on = %s where id = %s", (today - timedelta(days=40), last)
    )

    this = begin("가상 QT책 이번 호", 12_000)
    taken = [apply(this, name, grade, 1 + number % 2) for number, (name, grade) in enumerate(members)]
    taken.append(apply(this, "가상 은하", 2))
    named = [deposits.deposit_name(name, order["number"]) for (name, _), order in zip([*members, ("가상 은하", 2)], taken, strict=True)]
    pay(named[0], taken[0]["amount"], 0)  # 자동 확인
    pay(named[0], taken[0]["amount"], 25)  # 두 번 입금
    by_name = pay("바다", taken[1]["amount"], 1)
    deposits.link(conn, church, by_name, taken[1]["number"], False, me)  # 사람 확인
    pay(named[2], taken[2]["amount"] - 2_000, 2)  # 금액이 다름
    pay(str(taken[3]["number"]), taken[3]["amount"], 3)  # 번호만
    deposits.dismiss(conn, pay("가상상회", 50_000, 4), me)  # 신청 없음
    pay("김가상", 12_000, 5)  # 후보 없음
    orders.cancel(conn, taken[7]["number"])
    states = {
        taken[2]["number"]: ("failed", "받는 번호를 확인해 주세요."),
        taken[3]["number"]: ("unsure", letters.UNKNOWN), taken[4]["number"]: ("draft", None), taken[5]["number"]: ("sent", None),
    }
    for number, (state, reason) in states.items():
        conn.execute(
            """update letters set state = %(state)s, reason = %(reason)s, started_at = now(),
                 sent_at = case when %(state)s = 'sent' then now() end where order_number = %(number)s""",
            {"state": state, "reason": reason, "number": number},
        )
    orders.add_offer(conn, "가상 QT책 다음 호", 12_000, today + timedelta(days=60), "", me)
    phone = bank_phones.add(conn, "가상 입금 알림 휴대폰")
    conn.execute("update bank_phones set key_hash = %s, linked_at = now(), seen_at = now() where id = %s", (secrets.token_bytes(32), phone))


def fill_events(conn: Conn, base: Church, now: datetime) -> None:
    """받는 중인 겨울캠프(신청의 모든 상태, 방 배정 초안)와 끝난 여름캠프(후기, 결산). fill_orders 뒤에 부른다."""
    row = conn.execute("select id, name, role from teachers where login_id = 'demo'").fetchone()
    assert row is not None
    me, today, church = Teacher(row["id"], row["name"], row["role"]), now.date(), preferences.current(conn, base)
    team = [each["id"] for each in conn.execute("select id from teachers where role <> 'tablet' order by id limit 3")]

    def begin(name: str, folder: str, starts_on: date, nights: int, price: int, capacity: int) -> int:
        made = conn.execute(
            "insert into events (name, held_on, folder_id, folder_link) values (%s, %s, %s, 'https://drive.google.com/') returning id",
            (name, starts_on, folder),
        ).fetchone()
        assert made is not None
        days = [starts_on + timedelta(days=number) for number in range(nights + 1)]
        times = [(day, meal) for day in days for meal in ("아침", "점심", "저녁")][1:-1]  # 점심에 도착해 점심을 먹고 돌아온다.
        body = signups.SignupBody(
            ends_on=days[-1], place="푸른숲 수련원", price=price, closes_on=starts_on - timedelta(days=7), capacity=capacity,
            note="신청 뒤 본인 신청 화면의 링크를 보관해 주세요.", asks=["gender", "bus", "allergies", "medicine"],
            meals=[signups.MealBody(day=day, name=meal) for day, meal in times],
            meals_lock_at=datetime.combine(starts_on - timedelta(days=3), datetime.min.time(), KST) + timedelta(hours=18),
            gathering="오전 10시 교회 앞", supplies="세면도구, 겉옷, 성경책",
        )
        signups.save(conn, made["id"], body, me)
        orders.open_offer(conn, signups.with_form(conn, made["id"])["offer_id"], church)
        return int(made["id"])

    def apply(event_id: int, count: int) -> list[Row]:
        meals = [meal["id"] for meal in signups.meals(conn, event_id)]
        found = orders.offer(conn, signups.with_form(conn, event_id)["offer_id"])
        made = []
        for number, (name, first_year, _) in enumerate((*STUDENTS, ("가상 은하", today.year - 1, 0))[:count]):
            answers = signups.Answers(
                meals=meals if number % 3 else meals[1:], gender="남" if number % 2 else "여", bus=number != 2,
                allergies=["땅콩"] if number == 3 else ["우유", "달걀"] if number == 5 else [], medicine="" if number != 1 else "아침에 비염약",
                health_agreed=True,
            )
            order = intake.submit(
                conn, found, secrets.token_urlsafe(24), name, today.year - first_year + 1, phone_of(name), 1, answers
            )
            made.append({**order, "payer": deposits.deposit_name(name, order["number"])})
        intake.collect(conn, church)
        return made

    def pay(order: Row, minutes: int) -> None:
        orders.hold(conn)
        deposits.record_alert(conn, church, secrets.token_bytes(32), now + timedelta(minutes=minutes), order["amount"], order["payer"])

    winter = begin("가상 겨울캠프", "270122_겨울캠프", today + timedelta(days=23), 2, 50_000, 6)
    taken = apply(winter, 8)
    for minutes, order in enumerate(taken[:3]):
        pay(order, 40 + minutes)
    orders.cancel(conn, taken[4]["number"])
    intake.collect(conn, church)  # 빈자리를 대기 첫 번째 가정에 안내한다.
    for teacher_id in team[:2]:
        event_meals.join(conn, winter, teacher_id, [meal["id"] for meal in signups.meals(conn, winter)])
    for name in ("가는 버스", "오는 버스"):
        event_points.add_bus(conn, winter, name)
    event_rooms.draft(conn, winter, "room", 3)
    event_rooms.draft(conn, winter, "team", 3)

    summer, past = begin("가상 여름캠프", "260731_여름캠프", today + timedelta(days=30), 1, 40_000, 20), 180
    for minutes, order in enumerate(apply(summer, 6)):
        pay(order, 60 + minutes)
    for teacher_id in team:
        event_meals.join(conn, summer, teacher_id, [meal["id"] for meal in signups.meals(conn, summer)])
    receipt = Image.new("RGB", (600, 900), (250, 250, 246))
    pen = ImageDraw.Draw(receipt)
    for top in range(120, 780, 60):
        pen.rectangle((80, top, 520 - top % 180, top + 14), fill=(120, 120, 120))
    photo = io.BytesIO()
    receipt.save(photo, "JPEG")
    costs = [
        ("숙소", "푸른숲 수련원", 120_000), ("식비", "가상식당", 64_000), ("간식", "가상마트", 21_500), ("준비물", "가상문구", 18_000),
    ]
    for kind, shop, amount in costs:
        form = event_costs.ReceiptForm(spent_on=today - timedelta(days=150), amount=amount, kind=kind, shop=shop)
        event_costs.add(conn, summer, form, photo.getvalue(), me)
    # 만든 뒤에 모든 날짜를 지난여름으로 옮긴다.
    conn.execute("update events set held_on = held_on - %(d)s, ends_on = ends_on - %(d)s where id = %(id)s", {"d": past, "id": summer})
    conn.execute("update event_meals set day = day - %s where event_id = %s", (past, summer))
    conn.execute(
        "update event_forms set meals_lock_at = meals_lock_at - %(d)s * interval '1 day' where offer_id = (select id from offers where event_id = %(id)s)",
        {"d": past, "id": summer},
    )
    conn.execute(
        """update offers set closes_on = closes_on - %(d)s, opened_at = opened_at - %(d)s * interval '1 day' where event_id = %(id)s""",
        {"d": past, "id": summer},
    )
    conn.execute(
        """update personal.deposits set paid_at = paid_at - interval '160 days'
           where order_number in (select o.number from orders o join offers f on f.id = o.offer_id where f.event_id = %s)""",
        (summer,),
    )
    conn.execute(
        """update orders set ordered_at = ordered_at - interval '160 days'
           where offer_id = (select id from offers where event_id = %s)""",
        (summer,),
    )
    event_meals.freeze(conn, now)
    for teacher_id, (good, bad, change) in zip(team, (
        ("저녁 산책에서 처음 만난 아이들이 친해졌습니다", "버스가 20분 늦게 출발했습니다", "출발 시각을 30분 당기기"),
        ("조별로 간식을 만든 시간이 가장 즐거웠습니다", "비가 와서 물놀이를 못 했습니다", "비 오는 날의 실내 놀이 준비"),
        ("찬양 시간에 모두 함께 불렀습니다", "버스에서 멀미한 아이가 있었습니다", "멀미약과 봉투를 미리 준비"),
    ), strict=False):
        writer = Teacher(teacher_id, "", "teacher")
        event_reviews.write(conn, summer, event_reviews.ReviewForm(good=good, bad=bad, next=change), writer, today)


SONG_LIST = """{when} 송리스트를 공유드립니다!

1. 가상의 아침
2. 반짝이는 걸음 - AR
3. 함께 웃는 노래 - Ekey

연습은 10시에 시작합니다."""
SERMON = """{date} (주일) 주니어워십 설교

본문 : 눅 2:25-32
제목 : {title}

자료 1.
영상 / 전달 예정

자료 2.
{question} / 검은색 배경에 하얀 글씨로

자료 3.
오늘은 <{word}>을(를) 함께 배웁니다. (눅 2:25)

자료 4.
이번 주에 친구 한 명에게
먼저 인사해 봅시다."""
LYRICS = """가상의 아침이 밝아 오면
우리 함께 걸어가요

작은 손을 마주 잡고
반갑게 인사해요"""


def fill_calendar(conn: Conn) -> None:
    """저장소에 있는 한 해 일정표. 아이 정보가 없는 교회 일정이라 가상 자료와 함께 쓴다."""
    for path in sorted((Path(__file__).parents[1] / "plans").glob("*.json")):
        plan.register(conn, plan.from_file(json.loads(path.read_text(encoding="utf-8"))), "file", None)


def fill_captions(conn: Conn, church: Church, today: date) -> None:
    """가상 예배 세 주: 이번 주일은 방송 준비 완료, 다음 주일은 확인 중, 그다음 주일은 초안."""
    row = conn.execute("select id, name, role from teachers where login_id = 'demo'").fetchone()
    assert row is not None
    admin = Teacher(row["id"], row["name"], row["role"])
    titles = ["반짝이는 걸음", "함께 웃는 노래", "함께 웃는 노래 (느린 판)", "가상의 저녁"]
    studio.report(
        conn, studio.add(conn, "방송실 맥"), "ProPresenter (가상)", None, None,
        [studio.Title(f"demo-{number}", title, "가상 찬양") for number, title in enumerate(titles)],
    )
    first = upcoming_sunday(today)
    talks = [("무엇을 기다리고 있나요?", "기다림"), ("누구에게 먼저 다가갈까요?", "인사"), ("어떤 말을 나눌까요?", "고마움")]
    weeks = [first + timedelta(weeks=number) for number in range(3)]
    for day, (title, word) in zip(weeks, talks, strict=True):
        songs = SONG_LIST.format(when=f"{day.month}월 {day.day}일")
        sermon = SERMON.format(date=f"{day.year}. {day.month}. {day.day}.", title=title, question=title, word=word)
        captions.receive(conn, songs, "songs", day, "박가상", today)
        captions.receive(conn, sermon, "sermon", day, "최가상 목사", today)

    def look(day: date) -> Row:
        week = captions.view(conn, day, church.captions)
        assert week is not None
        return week

    for day in weeks[:2]:
        for song in look(day)["songs"]:
            if song["how"] == "missing" and not song["candidates"]:
                captions.write_lyrics(conn, song["id"], LYRICS, None)
            elif day == first and song["how"] == "missing":
                captions.link_song(conn, song["id"], song["candidates"][0]["uuid"], False)
    captions.edit_slide(conn, look(weeks[1])["slides"][3]["id"], "이번 주에 친구 두 명에게\n먼저 인사해 봅시다.", "", False)
    for check in look(first)["checks"]:
        captions.check_off(conn, first, check["key"], True, admin, church.captions)
    revision = look(first)["revision"]
    captions.confirm(conn, first, revision, admin, church.captions)
    captions.approve_by_hand(conn, first, revision, admin, church.captions)


def fill_wiki(conn: Conn) -> None:
    """지난 행사 두 건과 이어진 페이지 네 개. 문장마다 가상 후기를 근거로 단다."""
    row = conn.execute("select id from teachers where login_id = 'demo'").fetchone()
    assert row is not None
    admin = int(row["id"])

    def put(kind: wiki.Kind, title: str, texts: list[tuple[str, str, list[int]]], links: set[int], facts: Row | None = None) -> int:
        sentences = [{"section": section, "text": text, "sources": sources} for section, text, sources in texts]
        return wiki.put(conn, None, kind, title, sentences, "가상 자료", admin, facts=facts, links=links)[0]

    for sample in SAMPLES[:2]:
        record, name = sample.record, sample.record["name"]
        base = int(wiki.add_source(conn, f"demo:{name}", "record", f"{name} 앱 기록", wiki_draft.record_text(record))["id"])
        first, second, third = (
            int(wiki.add_source(conn, f"demo:{name}:{n}", "review", "행사 후기", text)["id"]) for n, text in enumerate(sample.reviews)
        )
        if "캠프" in name:
            place = put("place", record["place"], [("정보", "방이 추워 담요를 더 준비합니다", [third])], set())
            idea = put("idea", "조별 보물찾기", [("해 본 결과", "처음 온 아이도 금방 어울렸습니다", [first, second])], set())
            supply = put("supply", "겨울 준비물", [("목록", "여분 담요", [third])], set())
            texts = [
                (wiki.GOOD, "조별 보물찾기의 반응이 가장 좋았습니다", [first, second]), (wiki.BAD, "저녁 예배가 길어 1학년이 지루해했습니다", [second]),
                (wiki.NEXT, "저녁 예배를 줄입니다", [second, third]), (wiki.SUPPLIES, "가상상회에서 간식을 준비했습니다", [base]),
            ]
            links = {place, idea, supply}
        else:
            idea = put("idea", "가게 번호표", [("해 본 결과", "번호표를 나누니 줄이 짧아졌습니다", [first, second])], set())
            texts = [
                (wiki.GOOD, "번호표를 나누어 기다리는 시간이 줄었습니다", [first, second]), (wiki.BAD, "인기 있는 문구가 일찍 떨어졌습니다", [third]),
                (wiki.NEXT, "늦게 온 학년의 문구를 따로 남겨 둡니다", [third]), (wiki.SUPPLIES, "가상상회에서 문구와 간식을 준비했습니다", [base]),
            ]
            links = {idea}
        put("event", f"{record['starts_on'][:4]} {name}", texts, links, wiki_facts.facts(record))


def fill_extra(conn: Conn, base: Church, now: datetime) -> None:
    """결석 돌봄, 대타 요청, 안전 카드와 사고 기록, 음향 장면과 채널. 아이 문서와 설정을 만든 뒤에 부른다."""
    team = {row["name"]: Teacher(row["id"], row["name"], row["role"]) for row in conn.execute("select id, name, role from teachers")}
    ids = {row["name"]: row["id"] for row in conn.execute("select id, name from students")}
    author, today = team["이가상"], now.date()
    # 이슬은 2주 연속 결석, 두리는 미입력, 바다는 이번 주 생일.
    conn.execute("update students set created_at = %s where id = any(%s)", (SUNDAYS[0], [ids["가상 이슬"], ids["가상 두리"]]))
    for sunday in SUNDAYS[1:]:
        correct(conn, ids["가상 하늘"], sunday, "on_time")
        correct(conn, ids["가상 이슬"], sunday, "absent")
        correct(conn, ids["가상 두리"], sunday, None)
    set_field(conn, ids["가상 바다"], "basic", "birthday", None, date(2015, today.month, min(today.day, 28)).isoformat(), author)
    care.remind(conn, preferences.current(conn, base), today)

    cover.add_away(conn, upcoming_sunday(today) + timedelta(weeks=2), author, today)

    child = ids["가상 노을"]
    set_field(conn, child, "safety", "emergency_contacts", None, ["할머니 010-0000-1002", "이모 010-0000-1003"], author)
    set_field(conn, child, "safety", "pickup_people", None, ["어머니", "할머니"], author)
    fall = safety.Incident(
        happened_at=now - timedelta(days=3), place="2층 복도", what="뛰다가 넘어져 무릎이 까짐", action="소독하고 밴드를 붙임", guardian_told=False
    )
    first = safety.record(conn, child, fall, author, now)
    told = safety.Correction(**{**dict(fall), "guardian_told": True}, reason="보호자에게 전화로 알림")
    safety.record(conn, child, told, author, now, first)

    parts = [("시작 전", "대기 음악"), ("찬양", "찬양 팀"), ("기도와 광고", "말하는 마이크"), ("설교", "설교 마이크"), ("마침", "대기 음악")]
    sound.save_scenes(conn, parts)
    for number, name in ((1, "설교 마이크"), (2, "사회 마이크"), (3, "기도 마이크")):
        conn.execute("insert into sound_channels (number, name, target_db) values (%s, %s, -24)", (number, name))
    conn.execute(
        "insert into sound_backups (made_on, kept_at, teacher_id) values (%s, '가상 USB', %s)", (today - timedelta(days=4), team["김가상"].id)
    )


def add_accounts(conn: Conn) -> None:
    """인터넷에 공개하는 데모는 DEMO_PASSWORD로 비밀번호를 바꾼다."""
    password = os.environ.get("DEMO_PASSWORD", "demo-password")
    add_teacher(conn, "demo", "김가상", password, "admin", None)
    for number, teacher in enumerate(("이가상", "박가상"), start=2):
        add_teacher(conn, f"demo{number}", teacher, password, "teacher", None)
    add_teacher(conn, "tablet", "학생용 태블릿", password, "tablet", None)


def write_documents(conn: Conn) -> None:
    """가상 반 두 개와 아이 문서. 이가상 선생님은 1반 아이의 문서만 고칠 수 있다."""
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
    # demo2는 담임만 맡은 선생님의 화면을 보는 계정이다.
    teachers.set_roles(conn, ids["demo2"], ["homeroom"])
    teachers.set_roles(conn, ids["demo3"], ["homeroom", "pastor", "events", "broadcast"])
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
    preferences.save(conn, church, "modules", {"on": sorted(get_args(preferences.Module))}, admin)
    now = datetime.now(KST)
    for form in (
        KindForm(name="교사 기도회", body="#{이름} 선생님, 오늘 저녁 8시에 교사 기도회가 있습니다.", audience="everyone", repeats="weekly", weekday=4, send_at=time(10)),
        KindForm(name="방송실 점검", body="예배 30분 전까지 마이크와 화면을 확인해 주세요.", audience="roles", roles=["broadcast"], repeats="weekly", weekday=7, send_at=time(9)),
        KindForm(name="교사 회의 안내", body="#{이름} 선생님, 이번 주일 예배 후 2층 회의실에서 교사 회의를 합니다.\n지난달 출석과 새 친구 이야기를 나눕니다.", audience="everyone", repeats="now"),
    ):
        alert_kinds.add(conn, form, now)
    alert_kinds.send_due(conn, now)
    todos.add(conn, "demo:connections", "연결", "카카오 채널이 연결되지 않았습니다", "#/connections", "admin")


def main() -> None:
    settings = settings_from_env()
    assert settings.photo_source == "demo" and settings.face_engine != "off", "데모 설정에서만 실행합니다"
    engine = open_engine(settings)
    assert engine is not None
    church = settings.church
    cipher = EmbeddingCipher(settings.face_key)
    fill_drive(settings.demo_drive_dir)
    fill_documents(settings.demo_drive_dir.with_name("demo-events"))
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
            fill_discussions(conn, datetime.now(KST))
            fill_orders(conn, church, datetime.now(KST))
            fill_events(conn, church, datetime.now(KST))
            fill_calendar(conn)
            fill_captions(conn, church, today)
            fill_wiki(conn)
            fill_extra(conn, church, datetime.now(KST))
        store = PhotoStore(settings.data_dir, church.view_px, church.thumb_px)
        PhotoSync(pool, LiveLinks(settings).photos, engine, store, cipher, church).run_once(today)


if __name__ == "__main__":
    main()
