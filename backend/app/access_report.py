"""열람 기록 보기. 이 맥에서만 실행하며, 앱의 화면과 주소에서는 볼 수 없다.

uv run python -m app.access_report --from 2026-12-01 --to 2026-12-31 --teacher 김가상 --child "가상 노을"
"""

import argparse
import sys
from collections.abc import Iterator
from datetime import date, timedelta
from typing import LiteralString

from app.config import settings_from_env
from app.db import Conn, open_pool
from app.deps import today

DAYS = 7
NAMES_SHOWN = 5
"""명단처럼 여러 명을 한 번에 본 기록에 적는 이름의 수. 나머지는 인원만 적는다."""


class NotFound(Exception):
    pass


def lines(conn: Conn, first: date, last: date, teacher: str | None = None, child: str | None = None) -> Iterator[str]:
    """한 줄에 한 건. 칸은 탭으로 나눈다. teacher는 이름이나 아이디, child는 이름이나 번호."""
    who = _ids(conn, "select id from teachers where name = %(text)s or login_id = %(text)s", teacher)
    if who == []:
        raise NotFound(f"'{teacher}' 선생님을 찾을 수 없습니다.")
    whom = _ids(conn, "select id from students where name = %(text)s or id::text = %(text)s", child)
    if child is not None and whom == []:
        if not child.isdecimal():
            raise NotFound(f"'{child}' 아이를 찾을 수 없습니다. 영구 삭제한 학생은 번호로 찾아 주세요.")
        whom = [int(child)]
    names = {row["id"]: row["name"] for row in conn.execute("select id, name from students")}
    yield "\t".join(("시각", "선생님", "한 일", "대상", "아이", "접속 주소"))
    with conn.cursor(name="access") as rows:
        rows.execute(
            """select l.at, l.action, l.target, l.children, l.address, t.name, t.login_id
               from audit.access_log l left join teachers t on t.id = l.teacher_id
               where l.at >= %(first)s and l.at < %(last)s::date + 1
                 and (%(who)s::bigint[] is null or l.teacher_id = any(%(who)s))
                 and (%(whom)s::bigint[] is null or l.children && %(whom)s::bigint[]) order by l.id""",
            {"first": first, "last": last, "who": who, "whom": whom},
        )
        for row in rows:
            seen = [number for number in row["children"] if whom is None or number in whom]
            shown = ", ".join(f"{names.get(number, '삭제한 학생')}({number})" for number in seen[:NAMES_SHOWN])
            rest = len(row["children"]) - min(len(seen), NAMES_SHOWN)
            yield "\t".join(_plain(cell) for cell in (
                f"{row['at']:%Y-%m-%d %H:%M:%S}", f"{row['name']}({row['login_id']})" if row["name"] else "로그인하지 않음",
                row["action"], row["target"], f"{shown} 외 {rest}명" if shown and rest else shown, row["address"] or "",
            ))


def _plain(text: str) -> str:
    """이름에 넣은 줄바꿈이나 탭으로 가짜 줄을 만들지 못하게 한다."""
    return "".join(letter if letter.isprintable() else " " for letter in text)


def _ids(conn: Conn, query: LiteralString, text: str | None) -> list[int] | None:
    return None if text is None else [row["id"] for row in conn.execute(query, {"text": text})]


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.access_report", description="누가 어느 아이의 정보를 봤는지 출력합니다.")
    parser.add_argument("--from", dest="first", type=date.fromisoformat, help=f"시작 날짜. 예: 2026-12-01. 없으면 최근 {DAYS}일")
    parser.add_argument("--to", dest="last", type=date.fromisoformat, help="끝 날짜. 없으면 오늘")
    parser.add_argument("--teacher", help="선생님의 이름이나 아이디")
    parser.add_argument("--child", help="아이의 이름이나 번호")
    args = parser.parse_args()
    last = args.last or today()
    first = args.first or last - timedelta(days=DAYS - 1)
    with open_pool(settings_from_env().database_url) as pool, pool.connection() as conn:
        try:
            for line in lines(conn, first, last, args.teacher, args.child):
                print(line)
        except NotFound as error:
            sys.exit(str(error))


if __name__ == "__main__":
    main()
