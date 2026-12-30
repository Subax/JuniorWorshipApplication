"""행사의 신청, 식사 인원, 방과 조, 당일 확인, 공지, 후기, 결산. 행사와 할 일, 문서는 api_events.py에 있다.

명단이 나오는 주소는 행사 담당과 교역자만 연다. 내 식사, 후기, 영수증 등록은 모든 선생님에게 열려 있다.
취소와 복구, 입금 연결, 편지함은 신청과 입금의 주소(api_orders.py)를 함께 쓴다.
"""

from datetime import date
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Cookie, Depends, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, ValidationError

from app import (
    auth, connections, event_costs, event_meals, event_notices, event_points, event_record, event_reviews, event_rooms, event_steps, intake,
    orders, permissions, signups, tablet_pin,
)
from app.api_orders import EXCEL, Editor, Viewer
from app.auth import Teacher
from app.config import Church, Short
from app.db import Conn, Row, log_access, log_view
from app.deps import Account, ChurchNow, Db, Me, Services, module_on, today
from app.event_notices import NoticesForm
from app.event_reviews import ReviewForm
from app.forms import BadValue, Refused, reason
from app.images import UnreadableImage
from app.privacy import refuse_names

MAX_PHOTO = 20 * 1024 * 1024
PRIVATE = {"Cache-Control": "private, no-store"}
Meals = Annotated[list[int], Field(max_length=60)]
Token = Annotated[str, Cookie()]


class MealsBody(BaseModel):
    meals: Meals


class DraftBody(BaseModel):
    size: Annotated[int, Field(ge=2, le=100)]
    """한 방이나 한 조의 최대 인원."""


class RoomBody(BaseModel):
    name: Short
    gender: signups.Gender | None = None


class PlaceBody(BaseModel):
    room_id: int | None
    by_hand: bool = True
    """옮긴 일을 되돌릴 때, 옮기기 전에 사람이 정한 것이 아니었으면 false."""


class BusBody(BaseModel):
    name: Short


class HereBody(BaseModel):
    here: bool


def step(name: event_steps.Step) -> list[Any]:
    """행사에서 끈 준비 단계의 주소를 막는다."""

    def check(event_id: int, me: Me, conn: Db) -> None:
        event_steps.need(conn, event_id, name)

    return [Depends(check)]


def _file(body: bytes, name: str) -> Response:
    return Response(
        body, media_type=EXCEL, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}", **PRIVATE}
    )


def signups_router(services: Services) -> APIRouter:
    api = APIRouter(prefix="/api/events/{event_id}", dependencies=[module_on("events")])
    base = services.settings

    def share(conn: Conn, church: Church, event: Row) -> dict[str, Any] | None:
        """단톡방 공유에 쓰는 값. 전송은 사람이 화면에서 한다."""
        if event["state"] != "open":
            return None
        price = f"참가비 {event['price']:,}원" if event["price"] else "참가비 없음"
        title = f"{event['name']} 신청"
        description = f"{price}, {event['closes_on'].month}월 {event['closes_on'].day}일까지 신청해 주세요."
        url = f"{base.public_url}/#/order/{event['token']}" if base.public_url else None
        return {
            "title": title, "description": description, "url": url,
            "text": f"[{church.ministry}] {title}\n{description}" + (f"\n{url}" if url else ""),
            "kakao_js_key": connections.current(conn, base).kakao_js_key or None,
        }

    # 신청 양식과 명단

    def form(conn: Conn, church: Church, event_id: int, me: Teacher) -> dict[str, Any]:
        event = signups.event(conn, event_id)
        names = ("id", "name", "starts_on", "ends_on", "place", "offer_id", "price", "closes_on", "note", "state", "capacity",
                 "meals_lock_at", "gathering", "supplies")
        return {
            **{name: event[name] for name in names},
            "asks": event["asks"] or [],
            "ask_choices": signups.ASKS,
            "meals": signups.meals(conn, event_id),
            "notices_approved": event["approved_at"] is not None,
            "can_edit": permissions.edits_orders(me),
            "can_see_list": permissions.sees_orders(me),
            "account_ready": church.orders.account_ready,
            "share": share(conn, church, event),
        }

    @api.get("/signup")
    def read_form(event_id: int, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """양식을 아직 저장하지 않은 행사이면 state와 offer_id가 null이다."""
        return form(conn, church, event_id, me)

    @api.put("/signup", dependencies=step("signup"))
    def save_form(event_id: int, body: signups.SignupBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        intake.collect(conn, church)
        warning = refuse_names(conn, body.place, body.note, body.gathering, body.supplies, *(meal.name for meal in body.meals))
        signups.save(conn, event_id, body, me)
        return {**form(conn, church, event_id, me), "warning": warning}

    @api.post("/signup/open")
    def open_form(event_id: int, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        orders.hold(conn)  # 다른 선생님이 동시에 신청 단계를 끄는 일과 겹치지 않게 한다.
        event_steps.need(conn, event_id, "signup")
        orders.open_offer(conn, signups.with_form(conn, event_id)["offer_id"], church)
        log_access(conn, me.id, "행사 신청 받기 시작", str(event_id))
        return form(conn, church, event_id, me)

    @api.post("/signup/close", dependencies=step("signup"))
    def close_form(event_id: int, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        orders.close_offer(conn, signups.with_form(conn, event_id)["offer_id"])
        log_access(conn, me.id, "행사 신청 마감", str(event_id))
        return form(conn, church, event_id, me)

    def listed(conn: Conn, church: Church, event_id: int, me: Teacher) -> dict[str, Any]:
        intake.collect(conn, church)
        event = signups.with_form(conn, event_id)
        rows = signups.applications(conn, event)
        log_view(conn, me.id, "행사 신청 명단 조회", [row["student_id"] for row in rows if row["student_id"]], str(event_id))
        told = event_notices.told(conn, rows)
        names = ("number", "state", "waiting_number", "offered_until", "missed", "child_name", "grade", "class_name", "phone", "student_id",
                 "student", "suggestion", "amount", "paid_amount", "short_reason", "signs", "ordered_at", "meals", "gender", "bus", "allergies", "medicine",
                 "health_agreed")
        return {
            "asks": event["asks"],
            "meals": signups.meals(conn, event_id),
            "counts": signups.counts(rows, event["capacity"]),
            "applications": [{**{name: row[name] for name in names}, "told": told.get(row["number"])} for row in rows],
        }

    @api.get("/applications", dependencies=step("signup"))
    def read_applications(event_id: int, me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return listed(conn, church, event_id, me)

    @api.post("/applications/{number}/accept", dependencies=step("signup"))
    def accept(event_id: int, number: int, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """전화로 답한 대기 가정을 대신해 수락한다."""
        intake.collect(conn, church)
        signups.accept(conn, event_id, number)
        log_access(conn, me.id, "행사 대기 자리 수락", str(number))
        return listed(conn, church, event_id, me)

    @api.put("/applications/{number}/meals", dependencies=step("meals"))
    def change_child_meals(
        event_id: int, number: int, body: MealsBody, me: Editor, conn: Db, church: ChurchNow
    ) -> dict[str, Any]:
        intake.collect(conn, church)
        signups.change_meals(conn, event_id, number, body.meals)
        log_access(conn, me.id, "행사 끼니 수정", str(number))
        return listed(conn, church, event_id, me)

    # 식사 인원과 함께하는 선생님

    def kitchen(conn: Conn, church: Church, event_id: int) -> dict[str, Any]:
        intake.collect(conn, church)
        event = signups.event(conn, event_id)
        rows = event_meals.sheet(conn, event_id)
        return {
            "locks_at": event["meals_lock_at"],
            "meals": rows,
            "changed": [row for row in rows if row["changed_to"]],
            "teachers": event_meals.teachers(conn, event_id),
            "unanswered": event_meals.unanswered(conn, event),
        }

    @api.get("/meals", dependencies=step("meals"))
    def read_meals(event_id: int, me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return kitchen(conn, church, event_id)

    @api.get("/meals.xlsx", dependencies=step("meals"))
    def download_meals(event_id: int, me: Viewer, conn: Db, church: ChurchNow) -> Response:
        rows, event = kitchen(conn, church, event_id)["meals"], signups.event(conn, event_id)
        return _file(event_meals.kitchen_file(event, rows), f"{event['name']} 식당 전달표.xlsx")

    @api.get("/me")
    def read_my_part(event_id: int, me: Me, conn: Db) -> dict[str, Any]:
        mine = next((row["meals"] for row in event_meals.teachers(conn, event_id) if row["id"] == me.id), None)
        meals = signups.meals(conn, event_id)
        return {"joins": mine is not None, "chosen": [meal["id"] for meal in meals if meal["id"] in (mine or [])], "meals": meals}

    @api.put("/me")
    def join(event_id: int, body: MealsBody, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """함께하는 선생님으로 등록하고 먹을 식사를 고른다."""
        return add_teacher(event_id, me.id, body, conn, church)

    @api.delete("/me")
    def leave(event_id: int, me: Me, conn: Db, church: ChurchNow) -> dict[str, bool]:
        return drop_teacher(event_id, me.id, conn, church)

    @api.put("/teachers/{teacher_id}", dependencies=step("meals"))
    def change_teacher(event_id: int, teacher_id: int, body: MealsBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return add_teacher(event_id, teacher_id, body, conn, church)

    @api.delete("/teachers/{teacher_id}", dependencies=step("meals"))
    def remove_teacher(event_id: int, teacher_id: int, me: Editor, conn: Db, church: ChurchNow) -> dict[str, bool]:
        return drop_teacher(event_id, teacher_id, conn, church)

    def add_teacher(event_id: int, teacher_id: int, body: MealsBody, conn: Conn, church: Church) -> dict[str, Any]:
        intake.collect(conn, church)
        signups.event(conn, event_id)
        if conn.execute("select 1 from teachers where id = %s and active and role <> 'tablet'", (teacher_id,)).fetchone() is None:
            raise Refused("선생님을 찾을 수 없습니다.")
        event_meals.join(conn, event_id, teacher_id, body.meals)
        return {"joins": True, "chosen": sorted(set(body.meals)), "meals": signups.meals(conn, event_id)}

    def drop_teacher(event_id: int, teacher_id: int, conn: Conn, church: Church) -> dict[str, bool]:
        intake.collect(conn, church)
        event_meals.leave(conn, event_id, teacher_id)
        return {"ok": True}

    # 방과 조

    def rooms(conn: Conn, event_id: int, kind: event_rooms.Kind, me: Teacher) -> dict[str, Any]:
        found = event_rooms.view(conn, event_id, kind)
        numbers = [child["number"] for people in (*(room["people"] for room in found["rooms"]), found["unplaced"]) for child in people]
        log_view(conn, me.id, "행사 배정 조회", orders.student_ids(conn, numbers), f"{event_id}:{kind}")
        return found

    @api.get("/rooms/{kind}", dependencies=step("rooms"))
    def read_rooms(event_id: int, kind: event_rooms.Kind, me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        intake.collect(conn, church)
        return rooms(conn, event_id, kind, me)

    @api.post("/rooms/{kind}/draft", dependencies=step("rooms"))
    def draft_rooms(event_id: int, kind: event_rooms.Kind, body: DraftBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        intake.collect(conn, church)
        event_rooms.draft(conn, event_id, kind, body.size)
        return rooms(conn, event_id, kind, me)

    @api.put("/rooms/{kind}/size", dependencies=step("rooms"))
    def change_size(event_id: int, kind: event_rooms.Kind, body: DraftBody, me: Editor, conn: Db) -> dict[str, Any]:
        event_rooms.keep_size(conn, event_id, kind, body.size)
        return rooms(conn, event_id, kind, me)

    @api.post("/rooms/{kind}", status_code=201, dependencies=step("rooms"))
    def add_room(event_id: int, kind: event_rooms.Kind, body: RoomBody, me: Editor, conn: Db) -> dict[str, Any]:
        event_rooms.add(conn, event_id, kind, body.name, body.gender)
        return rooms(conn, event_id, kind, me)

    @api.put("/rooms/{kind}/{room_id}", dependencies=step("rooms"))
    def change_room(event_id: int, kind: event_rooms.Kind, room_id: int, body: RoomBody, me: Editor, conn: Db) -> dict[str, Any]:
        event_rooms.change(conn, event_id, room_id, body.name, body.gender)
        return rooms(conn, event_id, kind, me)

    @api.delete("/rooms/{kind}/{room_id}", dependencies=step("rooms"))
    def remove_room(event_id: int, kind: event_rooms.Kind, room_id: int, me: Editor, conn: Db) -> dict[str, Any]:
        event_rooms.remove(conn, event_id, room_id)
        return rooms(conn, event_id, kind, me)

    @api.put("/rooms/{kind}/people/{number}", dependencies=step("rooms"))
    def move_child(event_id: int, kind: event_rooms.Kind, number: int, body: PlaceBody, me: Editor, conn: Db) -> dict[str, Any]:
        event_rooms.move(conn, event_id, kind, number, body.room_id, body.by_hand)
        return rooms(conn, event_id, kind, me)

    # 당일 확인할 버스. 누르는 화면은 tablet_router에 있다.

    @api.get("/points", dependencies=step("check"))
    def read_points(event_id: int, me: Viewer, conn: Db, church: ChurchNow) -> list[dict[str, Any]]:
        intake.collect(conn, church)
        return event_points.listed(conn, event_id)

    @api.post("/buses", status_code=201, dependencies=step("check"))
    def add_bus(event_id: int, body: BusBody, me: Editor, conn: Db, church: ChurchNow) -> list[dict[str, Any]]:
        event_points.add_bus(conn, event_id, body.name)
        return read_points(event_id, me, conn, church)

    @api.delete("/buses/{bus_id}", dependencies=step("check"))
    def remove_bus(event_id: int, bus_id: int, me: Editor, conn: Db, church: ChurchNow) -> list[dict[str, Any]]:
        event_points.remove_bus(conn, event_id, bus_id)
        return read_points(event_id, me, conn, church)

    # 공지

    def notices(conn: Conn, church: Church, event_id: int) -> dict[str, Any]:
        event = signups.with_form(conn, event_id)
        approver = conn.execute("select name from teachers where id = %s", (event["approved_by"],)).fetchone()
        return {
            "approved_at": event["approved_at"],
            "approved_by": approver["name"] if approver else None,
            "notices": event_notices.listed(conn, event["offer_id"], church),
        }

    @api.get("/notices", dependencies=step("notices"))
    def read_notices(event_id: int, me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return notices(conn, church, event_id)

    @api.put("/notices", dependencies=step("notices"))
    def save_notices(event_id: int, body: NoticesForm, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        warning = event_notices.save(conn, signups.with_form(conn, event_id)["offer_id"], body)
        return {**notices(conn, church, event_id), "warning": warning}

    @api.post("/notices/approve", dependencies=step("notices"))
    def approve_notices(event_id: int, body: NoticesForm, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """화면에 보이는 문구를 함께 보낸다. 저장된 문구와 다르면 승인하지 않는다."""
        event_notices.approve(conn, signups.with_form(conn, event_id)["offer_id"], body, me)
        log_access(conn, me.id, "행사 공지 승인", str(event_id))
        return notices(conn, church, event_id)

    # 후기

    @api.get("/review", dependencies=step("review"))
    def read_reviews(event_id: int, me: Me, conn: Db) -> dict[str, Any]:
        event = signups.event(conn, event_id)
        return {"name": event["name"], "can_write": event["ends_on"] < today(), **event_reviews.view(conn, event_id, me)}

    @api.put("/review", dependencies=step("review"))
    def write_review(event_id: int, body: ReviewForm, me: Me, conn: Db) -> dict[str, Any]:
        warning = event_reviews.write(conn, event_id, body, me, today())
        return {**event_reviews.view(conn, event_id, me), "warning": warning}

    # 영수증과 결산

    def read_receipt(
        conn: Conn, spent_on: date, amount: int, kind: str, shop: str
    ) -> event_costs.ReceiptForm:
        try:
            receipt = event_costs.ReceiptForm.model_validate({"spent_on": spent_on, "amount": amount, "kind": kind, "shop": shop})
        except ValidationError as error:
            raise BadValue(reason(error)) from None
        refuse_names(conn, receipt.shop)
        return receipt

    def known_kind(church: Church, kind: str) -> None:
        if kind not in church.receipt_kinds:
            raise BadValue("목록에 없는 분류입니다. 화면을 새로 열어 주세요.")

    def own_receipt(conn: Conn, event_id: int, receipt_id: int, me: Teacher, view: bool = False) -> None:
        """내가 등록한 영수증은 누구나, 다른 선생님의 것은 행사 담당이 고친다."""
        allowed = permissions.sees_orders(me) if view else permissions.edits_orders(me)
        if event_costs.receipt(conn, event_id, receipt_id)["added_by"] != me.id and not allowed:
            raise HTTPException(403, "내가 등록한 영수증만 열 수 있습니다.")

    @api.get("/receipts", dependencies=step("costs"))
    def read_receipts(event_id: int, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """행사 담당과 교역자는 모든 영수증과 결산을, 다른 선생님은 내가 등록한 영수증만 본다."""
        signups.event(conn, event_id)
        everything = permissions.sees_orders(me)
        return {
            "kinds": church.receipt_kinds,
            "receipts": event_costs.receipts(conn, event_id, None if everything else me.id),
            "totals": event_costs.totals(conn, event_id) if everything else None,
        }

    @api.post("/receipts", status_code=201, dependencies=step("costs"))
    def add_receipt(
        event_id: int, me: Me, conn: Db, church: ChurchNow, spent_on: Annotated[date, Form()], amount: Annotated[int, Form()],
        kind: Annotated[str, Form()], shop: Annotated[str, Form()] = "", photo: UploadFile | None = None,
    ) -> dict[str, int]:
        signups.event(conn, event_id)
        receipt = read_receipt(conn, spent_on, amount, kind, shop)
        known_kind(church, receipt.kind)
        body = photo.file.read(MAX_PHOTO + 1) if photo else None
        if body is not None and len(body) > MAX_PHOTO:
            raise HTTPException(413, "20MB 이하의 사진을 선택해 주세요.")
        try:
            return {"id": event_costs.add(conn, event_id, receipt, body, me)}
        except UnreadableImage:
            raise HTTPException(422, "사진 파일을 열 수 없습니다.") from None

    @api.put("/receipts/{receipt_id}", dependencies=step("costs"))
    def change_receipt(event_id: int, receipt_id: int, body: event_costs.ReceiptForm, me: Me, conn: Db, church: ChurchNow) -> dict[str, bool]:
        own_receipt(conn, event_id, receipt_id, me)
        if body.kind != event_costs.receipt(conn, event_id, receipt_id)["kind"]:
            known_kind(church, body.kind)
        refuse_names(conn, body.shop)
        event_costs.change(conn, receipt_id, body)
        return {"ok": True}

    @api.delete("/receipts/{receipt_id}", dependencies=step("costs"))
    def remove_receipt(event_id: int, receipt_id: int, me: Me, conn: Db) -> dict[str, bool]:
        own_receipt(conn, event_id, receipt_id, me)
        event_costs.remove(conn, receipt_id)
        log_access(conn, me.id, "영수증 삭제", f"{event_id}:{receipt_id}")
        return {"ok": True}

    @api.get("/receipts/{receipt_id}/photo.jpg", dependencies=step("costs"))
    def read_receipt_photo(event_id: int, receipt_id: int, me: Me, conn: Db) -> Response:
        own_receipt(conn, event_id, receipt_id, me, view=True)
        body = event_costs.photo(conn, receipt_id)
        if body is None:
            raise HTTPException(404, "사진이 없는 영수증입니다.")
        return Response(body, media_type="image/jpeg", headers=PRIVATE)

    @api.get("/settlement.xlsx", dependencies=step("costs"))
    def download_settlement(event_id: int, me: Viewer, conn: Db) -> Response:
        event = signups.event(conn, event_id)
        log_access(conn, me.id, "행사 결산표 내려받기", str(event_id))
        return _file(event_costs.settlement_file(conn, event), f"{event['name']} 결산.xlsx")

    @api.get("/record")
    def read_record(event_id: int, me: Viewer, conn: Db) -> dict[str, Any]:
        """위키가 쓰는 기록 모음."""
        return event_record.record(conn, event_id)

    return api


def tablet_router() -> APIRouter:
    """행사 당일의 인원 확인. 태블릿에서는 행사 기간에만, 선생님을 확인한 동안에만 이름이 열린다."""
    api = APIRouter(prefix="/api/tablet/events", dependencies=[module_on("events")])

    def happening(conn: Conn) -> list[Row]:
        return conn.execute(
            """select e.event_id as id, v.name from shown_events e join events v on v.id = e.event_id
               where %s between e.starts_on and e.ends_on and not 'check' = any(v.off_steps) order by v.id""",
            (today(),),
        ).fetchall()

    def check(conn: Conn, account: Teacher, event_id: int, token: str) -> int:
        """확인하는 선생님의 번호를 돌려준다."""
        event_steps.need(conn, event_id, "check")
        if account.role != "tablet" and permissions.sees_orders(account):
            return account.id
        if event_id not in {event["id"] for event in happening(conn)}:
            raise HTTPException(403, "행사 당일에만 사용할 수 있습니다.")
        teacher_id = auth.checker(conn, token) if account.role == "tablet" else account.id
        if teacher_id is None:
            raise HTTPException(403, "선생님 확인 시간이 지났습니다. 비밀번호를 다시 입력해 주세요.")
        return teacher_id

    @api.get("")
    def read_events(account: Account, conn: Db, church: ChurchNow) -> list[dict[str, Any]]:
        """오늘 진행 중인 행사와 확인할 버스, 식사."""
        intake.collect(conn, church)
        return [{**event, "points": event_points.listed(conn, event["id"])} for event in happening(conn)]

    @api.get("/{event_id}/{kind}/{point_id}")
    def read_people(
        event_id: int, kind: event_points.Kind, point_id: int, account: Account, conn: Db, jw_session: Token
    ) -> list[dict[str, Any]]:
        teacher_id = check(conn, account, event_id, jw_session)
        found = event_points.people(conn, event_id, kind, point_id)
        children = orders.student_ids(conn, (child["number"] for child in found))
        log_view(conn, teacher_id, "행사 인원 확인", children, f"{event_id}:{kind}:{point_id}")
        return found

    @api.put("/{event_id}/{kind}/{point_id}/{number}")
    def mark(
        event_id: int, kind: event_points.Kind, point_id: int, number: int, body: HereBody, account: Account, conn: Db,
        jw_session: Token,
    ) -> dict[str, bool]:
        teacher_id = check(conn, account, event_id, jw_session)
        event_points.mark(conn, event_id, kind, point_id, number, body.here, teacher_id)
        return {"ok": True}

    return api
