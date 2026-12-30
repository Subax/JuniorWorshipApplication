"""비밀번호의 기준. 교회 밖에서도 로그인 화면이 열리므로 짐작하기 쉬운 비밀번호를 받지 않는다."""

import re

from app.forms import BadValue

MIN_LENGTH = 10
MIN_OWN = 5
"""흔한 낱말, 아이디, 이어지는 글자를 뺀 뒤에 남아야 하는 글자 수."""

COMMON = (
    "password", "passwd", "passw0rd", "1q2w3e4r5t", "1q2w3e4r", "q1w2e3r4", "letmein", "welcome", "iloveyou", "monkey", "dragon", "football", "sunshine", "princess", "master", "login", "admin",
    "manager", "teacher", "student", "hello", "secret", "korea", "seoul", "church", "junior", "worship", "jesus", "christ", "bible",
    "amen", "hallelujah", "love", "apple", "samsung", "google", "naver", "kakao", "test",
    # 한글 자판으로 친 안녕, 사랑, 비밀번호, 관리자, 선생님, 교회, 예수, 하나님, 주님, 아멘, 할렐루야
    "dkssud", "tkfkd", "qlalfqjsgh", "rhksflwk", "tjstodsla", "rygghl", "ryghl", "dPtn", "gksksla", "wnsla", "dkaps", "gkffpffndi",
    "비밀번호", "안녕하세요", "사랑해", "관리자", "선생님", "교회", "예수님", "하나님", "주님", "아멘", "할렐루야",
)
RUNS = ("01234567890", "abcdefghijklmnopqrstuvwxyz", "qwertyuiop", "asdfghjkl", "zxcvbnm")
"""이어지는 글자. 거꾸로 친 것도 함께 뺀다."""
YEAR = re.compile(r"(19|20)\d\d")
REPEATED = re.compile(r"(.)\1+")


def problem(password: str, login_id: str) -> str | None:
    """받지 않는 까닭. 괜찮으면 None."""
    if len(password) < MIN_LENGTH:
        return f"비밀번호는 {MIN_LENGTH}자 이상으로 정해 주세요."
    typed, own_id = password.casefold(), login_id.strip().casefold()
    if len(own_id) >= 3 and own_id in typed:
        return "비밀번호에 아이디를 넣을 수 없습니다."
    left = typed
    for word in sorted(COMMON, key=len, reverse=True):
        left = left.replace(word.casefold(), "")
    left = _without_runs(REPEATED.sub(r"\1", YEAR.sub("", left)))
    if len(left) < MIN_OWN or len(set(left)) < MIN_OWN - 1:
        return "흔한 낱말이나 이어지는 숫자가 많아 짐작하기 쉽습니다. 서로 관계없는 낱말 세 개를 이어 정해 주세요."
    return None


def check(password: str, login_id: str) -> None:
    if (found := problem(password, login_id)) is not None:
        raise BadValue(found)


def _without_runs(text: str) -> str:
    for run in (*RUNS, *(run[::-1] for run in RUNS)):
        for size in range(len(run), 2, -1):
            for start in range(len(run) - size + 1):
                text = text.replace(run[start : start + size], "")
    return text
