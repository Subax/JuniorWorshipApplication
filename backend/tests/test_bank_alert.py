"""은행 알림 읽기. 문구는 모두 가상이며 실제 은행의 알림으로는 확인하지 않았다."""

from datetime import datetime

import pytest

from app.bank_alert import Paid, read
from app.sources import KST

NOW = datetime(2027, 1, 2, 14, 7, 30, tzinfo=KST)
AT = datetime(2027, 1, 2, 14, 5, tzinfo=KST)


@pytest.mark.parametrize("text", [
    "[Web발신]\n[KB]01/02 14:05\n123456**789\n노을27\n입금\n12,000\n잔액1,234,567",
    "[Web발신]\n신한 01/02 14:05\n110-***-123456\n입금 12,000\n잔액 1,234,567\n노을27",
    "농협 입금12,000원\n01/02 14:05 352-****-1234-12 노을27 잔액1,234,567원",
    "우리은행 01/02 14:05 *123456 입금 12,000원 노을27 잔액 1,234,567원",
    "입금 12,000원\n노을27 → 입출금통장(0000)\n잔액 1,234,567원\n2027.01.02 14:05",
    "노을27님이 12,000원을 보냈어요\n1월 2일 14:05",
    "입금 12,000원 | 노을27 | 오후 2:05",
    "하나 01/02 14:05 입금 １２，０００원 노을27",
])
def test_the_same_deposit_in_different_words(text: str) -> None:
    assert read(text, NOW) == Paid(AT, 12_000, "노을27")


def test_the_received_time_is_used_when_the_alert_has_none() -> None:
    assert read("입금 1원\n가상은하", NOW) == Paid(NOW.replace(second=0), 1, "가상은하")


def test_a_date_without_a_year_is_the_latest_past_day() -> None:
    found = read("입금 12,000원 노을27 12/31 23:59", NOW)
    assert isinstance(found, Paid) and found.paid_at == datetime(2026, 12, 31, 23, 59, tzinfo=KST)
    late = read("입금 12,000원 노을27 23:59", NOW.replace(hour=0))
    assert isinstance(late, Paid) and late.paid_at == datetime(2027, 1, 1, 23, 59, tzinfo=KST)


@pytest.mark.parametrize("text", [
    "출금 12,000원 노을27 잔액 1,000원", "체크카드 승인 12,000원 가상서점", "(광고) 입금하면 5,000원 드려요", "입출금통장에서 5,000원 이체",
])
def test_money_going_out_and_ads_are_ignored(text: str) -> None:
    assert read(text, NOW) == "ignored"


@pytest.mark.parametrize("text", [
    "입금 취소 12,000원 노을27",
    "입금 예정 12,000원 노을27",
    "입금 12,000원",
    "입금 노을27",
    "입금 12,000원 노을27\n바다28",
    "입금 12,000원 노을27 입금 24,000원",
    "입금 12,000원 노을27 13/45 14:05",
    "입금 12,000원 123456789",
    "새 소식이 있습니다",
])
def test_unclear_alerts_are_left_to_a_person(text: str) -> None:
    assert read(text, NOW) == "unread"
