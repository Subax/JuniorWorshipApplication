"""선생님의 신청과 입금 화면. 행사 담당과 관리자가 고치고 교역자는 보기만 한다.

입금, 휴대폰, 편지함, 신청 한 건을 고치는 주소는 QT책과 행사 신청이 함께 쓴다.
"""

from datetime import date
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, StringConstraints

from app import bank_file, bank_phones, connections, deposits, intake, letters, orders, permissions
from app.auth import Teacher
from app.config import Church, Short
from app.db import Conn, Row, log_access, log_view
from app.deps import Admin, ChurchNow, Db, Me, Services, confirm_password, module_on
from app.forms import BadValue

EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class OfferBody(BaseModel):
    name: Short
    price: Annotated[int, Field(ge=1, le=1_000_000)]
    closes_on: date
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    """보호자 화면에 보여 줄 안내."""


class StudentBody(BaseModel):
    student_id: int | None


class HandedBody(BaseModel):
    handed: bool


class LinkBody(BaseModel):
    number: int
    again: bool = False
    """이미 입금된 신청에 한 번 더 연결할 때 true."""


class NumbersBody(BaseModel):
    numbers: Annotated[list[int], Field(min_length=1, max_length=1000)]


class ShortBody(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    """금액보다 적게 입금했지만 확정하는 이유."""


class PhoneBody(BaseModel):
    name: Short


class LettersBody(BaseModel):
    ids: Annotated[list[int], Field(min_length=1, max_length=300)]


class ResendBody(BaseModel):
    not_received: bool = False
    """'확인 필요'인 안내를 보호자가 받지 않은 것을 확인했을 때 true."""


class PasswordBody(BaseModel):
    password: str = Field(max_length=200)


def _viewer(me: Me) -> Teacher:
    if not permissions.sees_orders(me):
        raise HTTPException(403, "신청과 입금은 행사 담당과 교역자만 볼 수 있습니다.")
    return me


def _editor(me: Me) -> Teacher:
    if not permissions.edits_orders(me):
        raise HTTPException(403, "신청과 입금은 행사 담당만 수정할 수 있습니다.")
    return me


Viewer = Annotated[Teacher, Depends(_viewer)]
Editor = Annotated[Teacher, Depends(_editor)]


def _book(offer_id: int, _: Viewer, conn: Db) -> int:
    """행사 신청은 정원과 공지 승인을 함께 다루는 행사 주소(app/api_signups.py)로만 고친다. 권한을 먼저 확인해, 권한이 없으면 신청이 있는지도 알 수 없다."""
    if orders.offer(conn, offer_id)["kind"] != "book":
        raise HTTPException(409, "행사 신청은 행사 화면에서 수정할 수 있습니다.")
    return offer_id


Book = Annotated[int, Depends(_book)]
HIDDEN = (
    "offer", "closes_on", "closed_at", "kind", "event_id", "starts_on", "cancelled_at", "meals", "seat", "queued_at", "offered_until",
    "undo_until",
)
"""신청 명단에 보내지 않는 칸. 신청받는 일의 값이거나 행사에만 있는 값이다."""


def orders_router(services: Services) -> APIRouter:
    api = APIRouter(prefix="/api/orders", dependencies=[module_on("orders", "events")])
    base = services.settings

    def share(conn: Conn, church: Church, offer: Row) -> dict[str, Any] | None:
        """단톡방 공유에 쓰는 값. 전송은 사람이 화면에서 한다."""
        if offer["state"] != "open":
            return None
        title = f"{offer['name']} 신청"
        description = f"{offer['price']:,}원, {offer['closes_on'].month}월 {offer['closes_on'].day}일까지 신청해 주세요."
        url = f"{base.public_url}/#/order/{offer['token']}" if base.public_url else None
        return {
            "title": title,
            "description": description,
            "url": url,
            "text": f"[{church.ministry}] {title}\n{description}" + (f"\n{url}" if url else ""),
            "kakao_js_key": connections.current(conn, base).kakao_js_key or None,
        }

    def view(conn: Conn, me: Teacher, what: str, rows: list[dict[str, Any]], target: object = "") -> None:
        """신청한 아이의 이름과 보호자의 연락처를 본 기록."""
        log_view(conn, me.id, what, orders.student_ids(conn, (row["number"] for row in rows)), str(target))

    def show(conn: Conn, church: Church, offer_id: int, me: Teacher) -> dict[str, Any]:
        intake.collect(conn, church)
        offer = orders.offer(conn, offer_id)
        rows = orders.orders(conn, offer_id)
        view(conn, me, "신청 명단 조회", rows, offer_id)
        return {
            **{name: offer[name] for name in ("id", "kind", "name", "price", "closes_on", "note", "state", "forgotten_at")},
            "can_edit": permissions.edits_orders(me),
            "account_ready": church.orders.account_ready,
            "share": share(conn, church, offer),
            "summary": orders.summary(rows),
            "orders": [{name: value for name, value in row.items() if name not in HIDDEN} for row in rows],
        }

    @api.get("/offers")
    def read_offers(me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """새 호를 만들 때는 목록의 첫 항목을 지난 호로 불러온다."""
        intake.collect(conn, church)
        return {
            "offers": orders.offers(conn),
            "can_edit": permissions.edits_orders(me),
            "account_ready": church.orders.account_ready,
            "deposits_open": deposits.waiting(conn),
            "letters_stopped": letters.troubled(conn),
            "letters_off": letters.off(church.alerts, connections.sends_alerts(conn, base, church), orders.taking(conn, church.modules)),
        }

    @api.post("/offers", status_code=201)
    def add_offer(body: OfferBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return show(conn, church, orders.add_offer(conn, **dict(body), me=me), me)

    @api.get("/offers/{offer_id}")
    def read_offer(offer_id: Book, me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        return show(conn, church, offer_id, me)

    @api.put("/offers/{offer_id}")
    def change_offer(offer_id: Book, body: OfferBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        orders.change_offer(conn, offer_id, **dict(body))
        return show(conn, church, offer_id, me)

    @api.delete("/offers/{offer_id}")
    def remove_offer(offer_id: Book, me: Editor, conn: Db) -> dict[str, bool]:
        orders.remove_draft(conn, offer_id)
        return {"ok": True}

    @api.post("/offers/{offer_id}/open")
    def open_offer(offer_id: Book, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        orders.open_offer(conn, offer_id, church)
        log_access(conn, me.id, "신청 받기 시작", str(offer_id))
        return show(conn, church, offer_id, me)

    @api.post("/offers/{offer_id}/close")
    def close_offer(offer_id: Book, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        orders.close_offer(conn, offer_id)
        log_access(conn, me.id, "신청 마감", str(offer_id))
        return show(conn, church, offer_id, me)

    @api.post("/offers/{offer_id}/students")
    def accept_students(offer_id: Book, me: Editor, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """제안한 학생을 모두 연결한다."""
        orders.accept_suggestions(conn, offer_id)
        log_access(conn, me.id, "신청 학생 연결", str(offer_id))
        return show(conn, church, offer_id, me)

    @api.get("/offers/{offer_id}/handout")
    def print_handout(offer_id: Book, me: Viewer, conn: Db, church: ChurchNow) -> list[dict[str, Any]]:
        intake.collect(conn, church)
        rows = orders.orders(conn, offer_id)
        view(conn, me, "나눠 줄 명단 인쇄", rows, offer_id)
        return orders.handout_rows(rows)

    @api.get("/offers/{offer_id}/handout.xlsx")
    def download_handout(offer_id: Book, me: Viewer, conn: Db, church: ChurchNow) -> Response:
        intake.collect(conn, church)
        offer, rows = orders.offer(conn, offer_id), orders.orders(conn, offer_id)
        view(conn, me, "나눠 줄 명단 내려받기", rows, offer_id)
        name = quote(f"{offer['name']} 나눠 줄 명단.xlsx", safe="")
        return Response(
            orders.handout(rows, offer["name"]), media_type=EXCEL,
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}", "Cache-Control": "private, no-store"},
        )

    @api.get("/expired")
    def read_expired(me: Admin, conn: Db, church: ChurchNow) -> list[Row]:
        return orders.expired(conn, church.orders.keep_days)

    @api.post("/offers/{offer_id}/forget")
    def forget(offer_id: int, body: PasswordBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, int]:
        confirm_password(conn, me, body.password)
        people = orders.forget(conn, offer_id, church.orders.keep_days)
        log_access(conn, me.id, "신청자 정보 삭제", str(offer_id))
        return {"people": people}

    # 신청 한 건

    @api.put("/applications/{number}/student")
    def link_student(number: int, body: StudentBody, me: Editor, conn: Db) -> dict[str, bool]:
        orders.link_student(conn, number, body.student_id)
        log_access(conn, me.id, "신청 학생 연결", str(number))
        return {"ok": True}

    @api.put("/applications/{number}/handed")
    def hand_over(number: int, body: HandedBody, me: Editor, conn: Db) -> dict[str, bool]:
        orders.hand_over(conn, number, body.handed, me)
        return {"ok": True}

    @api.post("/applications/{number}/cancel")
    def cancel_order(number: int, me: Editor, conn: Db, church: ChurchNow) -> dict[str, bool]:
        intake.collect(conn, church)
        orders.cancel(conn, number, by_staff=True)
        log_access(conn, me.id, "신청 취소", str(number))
        return {"ok": True}

    @api.post("/applications/{number}/restore")
    def restore_order(number: int, me: Editor, conn: Db, church: ChurchNow) -> dict[str, str | None]:
        """note는 원래 자리로 돌아가지 못한 이유. 취소한 직후이면 원래 순서와 자리로 돌아간다."""
        intake.collect(conn, church)
        note = orders.restore(conn, number)
        log_access(conn, me.id, "신청 복구", str(number))
        return {"note": note}

    @api.post("/applications/cancel")
    def cancel_orders(body: NumbersBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, list[int]]:
        """고른 신청을 한 번에 취소한다. 입금이 연결된 신청은 그대로 두고, 취소한 번호를 돌려준다."""
        intake.collect(conn, church)
        cancelled = orders.cancel_many(conn, body.numbers)
        log_access(conn, me.id, "신청 여러 건 취소", f"{len(cancelled)}건")
        return {"cancelled": cancelled}

    @api.post("/applications/restore")
    def restore_orders(body: NumbersBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, list[str]]:
        intake.collect(conn, church)
        notes = [f"{number}번: {note}" for number in sorted(set(body.numbers)) if (note := orders.restore(conn, number))]
        log_access(conn, me.id, "신청 여러 건 복구", f"{len(set(body.numbers))}건")
        return {"notes": notes}

    @api.post("/applications/{number}/confirm")
    def confirm_short(number: int, body: ShortBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, bool]:
        """일부만 입금된 신청을 이유를 적고 확정한다."""
        intake.collect(conn, church)
        deposits.confirm(conn, church, number, body.reason, me)
        log_access(conn, me.id, "일부 입금 확정", str(number))
        return {"ok": True}

    @api.delete("/applications/{number}/confirm")
    def undo_short(number: int, me: Editor, conn: Db, church: ChurchNow) -> dict[str, bool]:
        intake.collect(conn, church)
        orders.undo_short(conn, number)
        log_access(conn, me.id, "일부 입금 확정 취소", str(number))
        return {"ok": True}

    # 입금

    @api.get("/deposits")
    def read_deposits(me: Viewer, conn: Db, church: ChurchNow, everything: bool = False) -> list[dict[str, Any]]:
        intake.collect(conn, church)
        found = deposits.listed(conn, everything)
        view(conn, me, "입금 조회", [order for row in found for order in (row["order"], *row["candidates"]) if order])
        return found

    @api.post("/deposits/{deposit_id}/link")
    def link_deposit(deposit_id: int, body: LinkBody, me: Editor, conn: Db, church: ChurchNow) -> dict[str, int]:
        """left는 더 받아야 할 금액. 0보다 크면 일부 입금이며 아직 확정하지 않았다."""
        intake.collect(conn, church)  # 보호자가 방금 취소한 신청에 연결하지 않게 한다.
        order = deposits.link(conn, church, deposit_id, body.number, body.again, me)
        log_access(conn, me.id, "입금 연결", f"{deposit_id}:{body.number}")
        return {"left": 0 if order["state"] == "paid" else order["amount"] - order["paid_amount"]}

    @api.post("/deposits/{deposit_id}/none")
    def dismiss_deposit(deposit_id: int, me: Editor, conn: Db) -> dict[str, bool]:
        deposits.dismiss(conn, deposit_id, me)
        log_access(conn, me.id, "입금 신청 없음", str(deposit_id))
        return {"ok": True}

    @api.post("/deposits/{deposit_id}/release")
    def release_deposit(deposit_id: int, me: Editor, conn: Db) -> dict[str, bool]:
        number = deposits.release(conn, deposit_id)
        log_access(conn, me.id, "입금 연결 해제", f"{deposit_id}:{number or '신청 없음'}")
        return {"ok": True}

    @api.post("/deposits/file")
    def read_file(
        file: UploadFile, me: Editor, conn: Db, church: ChurchNow,
        day: Annotated[int | None, Form()] = None, clock: Annotated[int | None, Form()] = None,
        amount: Annotated[int | None, Form()] = None, payer: Annotated[int | None, Form()] = None,
        apply: Annotated[bool, Form()] = False,
    ) -> dict[str, Any]:
        """은행 거래 내역. apply가 아니면 미리보기만 한다. 열을 보내지 않으면 자동으로 찾는다. 파일은 저장하지 않는다."""
        sheet = bank_file.read(file.file.read(bank_file.MAX_BYTES + 1))
        chosen = {"day": day, "clock": clock, "amount": amount, "payer": payer}
        if day is None and amount is None and payer is None:
            chosen = sheet.guess()
        answer: dict[str, Any] = {"columns": sheet.columns(), "chosen": chosen, "applied": False, "rows": [], "counts": None}
        if chosen["day"] is None or chosen["amount"] is None or chosen["payer"] is None:
            if apply:
                raise BadValue("날짜, 입금액, 입금자명 칸을 모두 선택해 주세요.")
            return answer
        lines, unread = bank_file.deposits(sheet, bank_file.Columns.model_validate(chosen))
        intake.collect(conn, church)
        counts = deposits.merge_lines(conn, church, lines, apply)
        if apply:
            log_access(conn, me.id, "거래 내역 등록", f"{counts['new']}건")
        rows = [{"paid_at": line.paid_at, "has_time": line.has_time, "amount": line.amount, "payer": line.payer} for line in lines[:20]]
        return {**answer, "applied": apply, "rows": rows, "counts": {**counts, "unread": unread}}

    # 입금 알림 휴대폰. 설정이므로 관리자만 연결하고 해제한다.

    @api.get("/phones")
    def read_phones(me: Admin, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """휴대폰이 알림을 보낼 외부 주소를 함께 돌려준다."""
        intake.collect(conn, church)
        return {"phones": bank_phones.listed(conn), "server": f"{base.public_url}/api/bank" if base.public_url else None}

    @api.get("/phones/status")
    def read_phone_status(me: Viewer, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """행사 담당도 보는 연결 상태. unread는 최근 unread_days일 동안 읽지 못한 알림의 수, unread_at은 마지막 때이다."""
        intake.collect(conn, church)
        return {"phones": bank_phones.listed(conn), "unread_days": bank_phones.UNREAD_DAYS}

    @api.post("/phones", status_code=201)
    def add_phone(body: PhoneBody, me: Admin, conn: Db) -> dict[str, Any]:
        phone_id = bank_phones.add(conn, body.name)
        log_access(conn, me.id, "입금 알림 휴대폰 추가", str(phone_id))
        return {"id": phone_id, "code": bank_phones.new_code(conn, phone_id)}

    @api.post("/phones/{phone_id}/code")
    def renew_code(phone_id: int, me: Admin, conn: Db) -> dict[str, str]:
        if not bank_phones.exists(conn, phone_id):
            raise HTTPException(404, "휴대폰을 찾을 수 없습니다.")
        return {"code": bank_phones.new_code(conn, phone_id)}

    @api.delete("/phones/{phone_id}")
    def remove_phone(phone_id: int, me: Admin, conn: Db, church: ChurchNow) -> dict[str, bool]:
        intake.collect(conn, church)
        bank_phones.remove(conn, phone_id)
        log_access(conn, me.id, "입금 알림 휴대폰 해제", str(phone_id))
        return {"ok": True}

    # 보낼 편지함

    @api.get("/letters")
    def read_letters(me: Viewer, conn: Db, church: ChurchNow) -> list[dict[str, Any]]:
        intake.collect(conn, church)
        found = letters.listed(conn, church.alerts)
        view(conn, me, "보호자 안내 조회", found)
        return found

    @api.post("/letters/approve")
    def approve_letters(body: LettersBody, me: Editor, conn: Db) -> dict[str, int]:
        return {"approved": letters.approve(conn, body.ids, me)}

    @api.post("/letters/cancel")
    def cancel_letters(body: LettersBody, me: Editor, conn: Db) -> dict[str, int]:
        """여러 안내를 한 번에 제외한다."""
        cancelled = letters.cancel_many(conn, body.ids)
        log_access(conn, me.id, "보호자 안내 제외", f"{cancelled}건")
        return {"cancelled": cancelled}

    @api.post("/letters/{letter_id}/cancel")
    def cancel_letter(letter_id: int, me: Editor, conn: Db) -> dict[str, bool]:
        letters.cancel(conn, letter_id)
        return {"ok": True}

    @api.post("/letters/{letter_id}/resend")
    def resend_letter(letter_id: int, body: ResendBody, me: Editor, conn: Db) -> dict[str, bool]:
        letters.resend(conn, letter_id, body.not_received, me)
        return {"ok": True}

    @api.post("/letters/{letter_id}/settle")
    def settle_letter(letter_id: int, me: Editor, conn: Db) -> dict[str, bool]:
        """발송 내역에서 이미 보낸 것을 확인했다."""
        letters.settle(conn, letter_id)
        return {"ok": True}

    return api
