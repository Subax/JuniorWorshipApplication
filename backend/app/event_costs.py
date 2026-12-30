"""행사 결산. 수입은 신청에 연결된 입금에서, 지출은 영수증에서 센다. 영수증 사진은 맥미니에만 보관한다."""

from datetime import date
from typing import Annotated, Any, Literal, get_args

from openpyxl import Workbook
from pydantic import Field, StringConstraints

from app.auth import Teacher
from app.church_pictures import clean
from app.db import Conn, Row
from app.event_meals import finish
from app.forms import Form, Refused

Kind = Literal["식비", "간식", "숙소", "교통", "준비물", "강사비", "기타"]
KINDS: tuple[str, ...] = get_args(Kind)
MAX_PX = 1600


class ReceiptForm(Form):
    spent_on: date
    amount: Annotated[int, Field(ge=1, le=100_000_000)]
    kind: Kind
    shop: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    """가게나 업체 이름."""


def add(conn: Conn, event_id: int, form: ReceiptForm, photo: bytes | None, me: Teacher) -> int:
    body = clean(photo, MAX_PX) if photo is not None else None
    row = conn.execute(
        """insert into event_receipts (event_id, spent_on, amount, kind, shop, added_by) values (%s, %s, %s, %s, %s, %s) returning id""",
        (event_id, form.spent_on, form.amount, form.kind, form.shop, me.id),
    ).fetchone()
    assert row is not None
    if body is not None:
        conn.execute("insert into personal.receipt_photos (receipt_id, body) values (%s, %s)", (row["id"], body))
    return int(row["id"])


def change(conn: Conn, receipt_id: int, form: ReceiptForm) -> None:
    conn.execute(
        "update event_receipts set spent_on = %s, amount = %s, kind = %s, shop = %s where id = %s",
        (form.spent_on, form.amount, form.kind, form.shop, receipt_id),
    )


def remove(conn: Conn, receipt_id: int) -> None:
    conn.execute("delete from event_receipts where id = %s", (receipt_id,))


def receipt(conn: Conn, event_id: int, receipt_id: int) -> Row:
    row = conn.execute("select * from event_receipts where id = %s and event_id = %s", (receipt_id, event_id)).fetchone()
    if row is None:
        raise Refused("영수증을 찾을 수 없습니다.")
    return row


def photo(conn: Conn, receipt_id: int) -> bytes | None:
    row = conn.execute("select body from personal.receipt_photos where receipt_id = %s", (receipt_id,)).fetchone()
    return bytes(row["body"]) if row else None


def receipts(conn: Conn, event_id: int, only_of: int | None = None) -> list[Row]:
    return conn.execute(
        """select r.id, r.spent_on, r.amount, r.kind, r.shop, r.added_by, t.name as teacher,
                  exists (select from personal.receipt_photos p where p.receipt_id = r.id) as has_photo
           from event_receipts r join teachers t on t.id = r.added_by
           where r.event_id = %(event)s and (%(only)s::bigint is null or r.added_by = %(only)s) order by r.spent_on, r.id""",
        {"event": event_id, "only": only_of},
    ).fetchall()


def totals(conn: Conn, event_id: int) -> dict[str, Any]:
    income = conn.execute(
        """select coalesce(sum(d.amount), 0)::int as amount, count(*)::int as deposits
           from personal.deposits d join orders o on o.number = d.order_number join offers f on f.id = o.offer_id where f.event_id = %s""",
        (event_id,),
    ).fetchone()
    assert income is not None
    by_kind = {
        row["kind"]: row["amount"]
        for row in conn.execute(
            "select kind, sum(amount)::int as amount from event_receipts where event_id = %s group by kind order by 2 desc, 1", (event_id,)
        )
    }
    spent = sum(by_kind.values())
    return {"income": income["amount"], "deposits": income["deposits"], "spent": spent, "left": income["amount"] - spent, "by_kind": by_kind}


def settlement_file(conn: Conn, event: Row) -> bytes:
    """엑셀 결산표. 입금한 사람의 이름은 넣지 않는다."""
    total = totals(conn, event["id"])
    book = Workbook()
    page = book.active
    page.title = "결산"
    page.append([f"{event['name']} 결산"])
    page.append([])
    page.append(["수입", f"참가비 입금 {total['deposits']}건", total["income"]])
    for kind, amount in total["by_kind"].items():
        page.append(["지출", kind, amount])
    page.append(["지출 합계", None, total["spent"]])
    page.append(["남은 돈", None, total["left"]])
    summary_end = page.max_row
    page.append([])
    page.append(["영수증 번호", "날짜", "금액", "분류", "가게", "등록한 선생님", "사진"])
    header = page.max_row
    for row in receipts(conn, event["id"]):
        page.append([
            row["id"], row["spent_on"], row["amount"], row["kind"], row["shop"], row["teacher"], "있음" if row["has_photo"] else "없음",
        ])
    for line in page.iter_rows(min_row=3, min_col=3, max_col=3):
        line[0].number_format = "#,##0"
    for letter, width in zip("ABCDEFG", (14, 22, 14, 12, 28, 16, 8), strict=True):
        page.column_dimensions[letter].width = width
    return finish(book, [1, 3, summary_end - 1, summary_end, header])
