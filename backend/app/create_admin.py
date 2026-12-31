"""맥에서 실행하는 계정 명령.

python -m app.create_admin               첫 관리자 등록
python -m app.create_admin code          새 기기 확인 번호 보기. 모든 선생님이 10분 동안 함께 쓰는 번호
python -m app.create_admin demo          열람 전용 데모 계정(demo, demo). 가상 자료만 있는 서버에서만 만든다
"""

import sys
from getpass import getpass

from app import auth, logins, passwords, teachers
from app.auth import add_teacher
from app.config import Settings, settings_from_env
from app.db import Conn, log_access, migrate, open_pool
from app.forms import BadValue, Refused


def register(conn: Conn) -> None:
    login_id = input("아이디: ").strip()
    name = input("이름: ").strip()
    if not login_id or not name:
        raise SystemExit("아이디와 이름을 모두 입력해 주세요.")
    while True:
        password = getpass("비밀번호 (10자 이상): ")
        try:
            passwords.check(password, login_id)
            break
        except BadValue as error:
            print(error)
    add_teacher(conn, login_id, name, password, "admin", None)
    print("관리자 등록이 완료되었습니다.")


def make_code(conn: Conn) -> str:
    """화면에 보여 줄 안내."""
    code, seconds = logins.shared_code(conn)
    log_access(conn, None, "새 기기 확인 번호", "공용")
    return (
        f"확인 번호: {code[:4]} {code[4:]}\n"
        f"아이디와 비밀번호를 입력한 뒤 이 번호를 넣습니다. 앞으로 {seconds // 60}분 {seconds % 60}초 동안 모든 선생님이 쓸 수 있습니다.\n"
        "시간이 지나면 같은 명령으로 새 번호를 만듭니다."
    )


def make_demo(conn: Conn, settings: Settings) -> None:
    """누구나 아는 비밀번호이므로 보기만 할 수 있고, 실제 자료가 있는 서버에서는 만들지 않는다. 이미 있는 demo 계정은 권한을 낮춘다."""
    if settings.photo_source != "demo":
        raise SystemExit("가상 자료만 있는 서버에서만 만들 수 있습니다.")
    row = conn.execute("select id from teachers where login_id = 'demo'").fetchone()
    teacher_id = row["id"] if row else add_teacher(conn, "demo", "데모", "demo", "teacher", None)
    try:
        teachers.make_view_only(conn, teacher_id)
    except Refused as refusal:
        raise SystemExit(str(refusal)) from None
    auth.set_password(conn, teacher_id, "demo")
    logins.log_out_everywhere(conn, teacher_id)
    log_access(conn, None, "열람 전용 데모 계정", str(teacher_id))


def main() -> None:
    command = (sys.argv[1:] or [""])[0]
    if command not in ("", "code", "demo"):
        raise SystemExit(__doc__)
    settings = settings_from_env()
    with open_pool(settings.database_url) as pool, pool.connection() as conn:
        migrate(conn)
        if command == "":
            register(conn)
        elif command == "demo":
            make_demo(conn, settings)
            print("아이디 demo, 비밀번호 demo로 열람만 할 수 있습니다. 이전 로그인은 모두 끊었습니다.")
        elif settings.asks_new_devices:
            print(make_code(conn))
        else:
            print("이 서버는 확인 번호를 묻지 않습니다.")


if __name__ == "__main__":
    main()
