"""맥에서 실행하는 계정 명령.

python -m app.create_admin               첫 관리자 등록
python -m app.create_admin code [아이디]  새 기기 확인 번호 만들기. 아이디가 없으면 하나뿐인 관리자의 번호
"""

import sys
from getpass import getpass

from app import logins, passwords
from app.auth import add_teacher
from app.config import settings_from_env
from app.db import Conn, log_access, migrate, open_pool
from app.forms import BadValue


def register(conn: Conn) -> None:
    login_id = input("아이디: ").strip()
    name = input("이름: ").strip()
    if not login_id or not name:
        raise SystemExit("아이디와 이름이 필요합니다.")
    while True:
        password = getpass("비밀번호 (10자 이상): ")
        try:
            passwords.check(password, login_id)
            break
        except BadValue as error:
            print(error)
    add_teacher(conn, login_id, name, password, "admin", None)
    print("관리자 등록이 완료되었습니다.")


def make_code(conn: Conn, login_id: str | None) -> str:
    """화면에 보여 줄 안내."""
    rows = conn.execute(
        """select id, name from teachers
           where active and role <> 'tablet' and (login_id = %(login_id)s or %(login_id)s::text is null and role = 'admin') order by id""",
        {"login_id": login_id},
    ).fetchall()
    if len(rows) != 1:
        raise SystemExit("선생님을 찾을 수 없습니다. 아이디를 확인해 주세요." if login_id else "관리자가 여러 명입니다. 아이디를 함께 적어 주세요.")
    code = logins.new_code(conn, rows[0]["id"])
    log_access(conn, None, "새 기기 확인 번호", str(rows[0]["id"]))
    return (
        f"{rows[0]['name']} 선생님의 확인 번호: {code[:4]} {code[4:]}\n"
        f"아이디와 비밀번호를 입력한 뒤 이 번호를 넣습니다. {logins.CODE_MINUTES}분 동안 한 번만 쓸 수 있습니다.\n"
        "시간이 지나면 deploy/login-code.sh를 실행해 새 번호를 만듭니다."
    )


def main() -> None:
    command, *rest = sys.argv[1:] or [""]
    if command not in ("", "code"):
        raise SystemExit(__doc__)
    settings = settings_from_env()
    with open_pool(settings.database_url) as pool, pool.connection() as conn:
        migrate(conn)
        if command == "":
            register(conn)
        elif settings.asks_new_devices:
            print(make_code(conn, rest[0] if rest else None))
        else:
            print("이 서버는 확인 번호를 묻지 않습니다.")


if __name__ == "__main__":
    main()
