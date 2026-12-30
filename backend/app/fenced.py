"""컨테이너에서 이 맥의 내부 프로그램에 접속할 수 없는지 확인: python -m app.fenced

막는 규칙은 deploy/docker/fence.sh에 있다. 닫힌 포트의 '거절'은 맥까지 닿았다는 것이므로 막힌 것으로 보지 않는다.
"""

import errno
import socket
from collections.abc import Callable

HOST = "192.168.5.2"
"""colima의 가상 머신에서 본 이 맥의 주소."""
BLOCKED = (errno.EHOSTUNREACH, errno.ENETUNREACH)


def reaches(connect: Callable[[], int]) -> bool:
    return connect() not in BLOCKED


def _knock() -> int:
    with socket.socket() as knock:
        knock.settimeout(5)
        return knock.connect_ex((HOST, 9))


def main() -> None:
    if reaches(_knock):
        raise SystemExit("컨테이너에서 이 맥의 내부 프로그램에 접속할 수 있어 서버를 시작하지 않습니다. fence.sh의 규칙을 확인해 주세요.")


if __name__ == "__main__":
    main()
