"""은행 입금 알림의 글자에서 시각, 금액, 입금자명만 읽는다.

은행마다 문구가 다르므로 읽을 수 있는 것을 지워 가며 하나로 정해질 때만 입금으로 본다.
애매하면 '읽지 못함'으로 끝내고 사람이 은행 앱을 확인한다. 원문은 저장하지도 기록하지도 않는다.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

MAX_AMOUNT = 100_000_000


@dataclass(frozen=True)
class Paid:
    paid_at: datetime
    amount: int
    payer: str


_MONEY = r"(?<![\d,])(\d{1,3}(?:,\d{3})+|\d+)(?![\d,]*\d)"
_WHEN = re.compile(
    r"(?<![\d*-])(?:(?:(?P<year>\d{4})\s*[./년-]\s*)?(?P<month>\d{1,2})\s*[./월-]\s*(?P<day>\d{1,2})\s*일?\.?[\s,]*)?"
    r"(?P<half>오전|오후)?\s*(?P<hour>\d{1,2}):(?P<minute>\d{2})(?::\d{2})?(?!\d)"
)
_NOT_YET = re.compile(r"취소|정정|예정|요청|실패|대기|출금|오류")
_SENT = re.compile(r"출금|결제|승인|이체|인출|납부|송금")
_HIDDEN = (
    re.compile(r"(?:거래\s*후\s*)?잔[액고]\s*:?\s*[-\d,*]+\s*원?"),
    re.compile(r"\([\d*\s-]{2,}\)"),
    re.compile(r"(?<![가-힣A-Za-z\d])[\d*]+(?:-[\d*]+)+"),
    re.compile(r"(?<![가-힣A-Za-z\d*])(?:\d+\*+\d*|\*+\d+\*?)"),
    re.compile(r"(?<!\d)\d{9,}(?!\d)"),
    re.compile(r"\[[^\]\n]*\]"),
    re.compile(r"→[^\n]*"),
)
_BANK = re.compile(
    r"^\s*(?:KB|NH|IBK|SC|Sh)?\s?(?:국민|신한|우리|하나|농협|기업|제일|산업|씨티|수협|신협|새마을금고|우체국|부산|경남|광주|전북|제주"
    r"|카카오|토스|케이|iM|KB|NH|IBK)(?:은행|뱅크)?(?=\s|$)"
)
_LABELS = {
    "입금", "입금액", "입금자", "입금자명", "입금알림", "알림", "완료", "입금완료", "내역", "통장", "계좌", "내", "보낸분", "보낸이", "거래", "원", "원이",
    "되었습니다", "입금되었습니다", "됐어요", "되었어요", "입금됐어요", "입금되었어요", "에서", "으로", "로", "님이", "님", "을", "보냈어요", "Web발신",
    "인터넷", "모바일", "타행", "타행이체", "인터넷뱅킹", "폰뱅킹", "오픈뱅킹", "전자금융",
}


def read(text: str, received_at: datetime) -> Paid | Literal["ignored", "unread"]:
    """ignored는 출금과 광고처럼 입금이 아닌 알림이다."""
    text = unicodedata.normalize("NFKC", text).replace("입출금", " ")
    if "(광고)" in text:
        return "ignored"
    sent_to_me = re.search(rf"님이\s*{_MONEY}\s*원을\s*보냈", text)
    if "입금" not in text and not sent_to_me:
        return "ignored" if _SENT.search(text) else "unread"
    if _NOT_YET.search(text):
        return "unread"
    paid_at = _when(text, received_at)
    rest = _WHEN.sub("\n", text)
    for hidden in _HIDDEN:
        rest = hidden.sub("\n", rest)
    amount, rest = _amount(rest)
    payer = _payer(rest)
    if paid_at is None or amount is None or payer is None:
        return "unread"
    return Paid(paid_at, amount, payer)


def _when(text: str, received_at: datetime) -> datetime | None:
    """알림에 적힌 거래 시각. 없으면 받은 시각. 연도와 날짜가 없으면 받은 때에 가장 가까운 지난 날로 본다."""
    received_at = received_at.replace(second=0, microsecond=0)
    found = _WHEN.search(text)
    if found is None:
        return received_at
    hour = int(found["hour"])
    if found["half"]:
        hour = hour % 12 + (12 if found["half"] == "오후" else 0)
    try:
        at = received_at.replace(hour=hour, minute=int(found["minute"]))
        if found["month"]:
            at = at.replace(year=int(found["year"] or at.year), month=int(found["month"]), day=int(found["day"]))
            if not found["year"] and at > received_at + timedelta(days=1):
                at = at.replace(year=at.year - 1)
        elif at > received_at + timedelta(hours=1):
            at -= timedelta(days=1)
    except ValueError:
        return None
    return at


def _amount(text: str) -> tuple[int | None, str]:
    patterns = (rf"{_MONEY}\s*원", rf"입금액?\s*:?\s*{_MONEY}")
    for pattern in patterns:
        found = re.findall(pattern, text)
        if found:
            amount = int(found[0].replace(",", ""))
            if len(found) > 1 or not 0 < amount <= MAX_AMOUNT:
                return None, text
            return amount, re.sub(pattern, "\n", text)
    return None, text


def _payer(text: str) -> str | None:
    """남은 글자가 한 덩어리일 때만 입금자명으로 본다."""
    text = _BANK.sub("\n", re.sub(r"\(?Web발신\)?", "\n", text).lstrip())
    lines = []
    for line in text.splitlines():
        words = [word for word in re.split(r"[\s:|/·]+", line) if word.strip(".,!") and word.strip(".,!") not in _LABELS]
        if words:
            lines.append(re.sub(r"(?<=[가-힣\d])님이?$", "", " ".join(words).strip(".,!")))
    if len(lines) != 1 or not re.fullmatch(r"[가-힣A-Za-z0-9*(). ]{1,30}", lines[0]) or re.search(r"\d{7,}", lines[0]):
        return None
    return lines[0]
