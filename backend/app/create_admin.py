"""첫 관리자 등록: python -m app.create_admin"""

from getpass import getpass

from app.auth import add_teacher
from app.config import settings_from_env
from app.db import migrate, open_pool


def main() -> None:
    login_id = input("아이디: ").strip()
    name = input("이름: ").strip()
    password = getpass("비밀번호 (10자 이상): ")
    if not login_id or not name or len(password) < 10:
        raise SystemExit("아이디, 이름, 10자 이상의 비밀번호가 필요합니다.")
    with open_pool(settings_from_env().database_url) as pool, pool.connection() as conn:
        migrate(conn)
        add_teacher(conn, login_id, name, password, "admin", None)
    print("관리자 등록이 완료되었습니다.")


if __name__ == "__main__":
    main()
