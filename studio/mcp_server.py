"""예배 준비 에이전트의 전용 MCP 도구. 기능은 여섯 개뿐이며, 화면 넘기기와 삭제는 없다.

원고가 AI 회사로 전송될 수 있다. 관리자가 앱 설정에서 켠 동안에만 동작한다.

표준 입출력으로 한 줄에 JSON-RPC 메시지 하나를 주고받는다. 두 규격을 모두 지원한다.
- 2026-07-28: 요청마다 _meta에 판을 적는다. https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio
- 2025-11-25와 2025-06-18: 처음에 initialize로 판을 정한다. https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable, TextIO

import connection
from connection import Failed, Server
from propresenter import Presenter, ProPresenter

MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18")
_VERSION = "io.modelcontextprotocol/protocolVersion"
INFO = {"name": "juniorworship-captions", "version": "1.0.0"}
CACHE = {"ttlMs": 3_600_000, "cacheScope": "public"}
_DAY = {"type": "string", "description": "주일 날짜. 예: 2027-01-03"}


def _tool(name: str, title: str, description: str, properties: dict[str, Any], required: list[str], reads: bool) -> dict[str, Any]:
    schema = {"type": "object", "properties": properties, "required": required, "additionalProperties": False}
    # destructiveHint는 기본값이 true이므로 지우지 않는 도구임을 밝힌다.
    hints = {"readOnlyHint": reads, "destructiveHint": False}
    return {"name": name, "title": title, "description": description, "inputSchema": schema, "annotations": hints}


TOOLS = [
    _tool("list_captions", "자막 목록 읽기", "ProPresenter 보관함에 있는 찬양과 자막의 제목을 읽는다.", {}, [], True),
    _tool("read_order", "예배 순서 읽기", "ProPresenter의 현재 재생 목록을 읽는다.", {}, [], True),
    _tool(
        "find_song", "찬양 찾기", "제목으로 보관함의 곡을 찾는다. missing이 true이면 없는 곡이다. 가사를 인터넷에서 찾지 않는다.",
        {"title": {"type": "string", "description": "찬양 제목"}}, ["title"], True,
    ),
    _tool(
        "make_draft", "자막 초안 만들기",
        "원고 하나(송리스트 또는 설교 자료)로 초안을 만든다. 원고의 글을 고치지 말고 받은 그대로 넣는다. "
        "lyrics에는 사용자가 직접 보낸 가사만 넣는다.",
        {
            "text": {"type": "string", "description": "받은 원고 그대로"},
            "kind": {"type": "string", "enum": ["songs", "sermon"], "description": "songs는 송리스트, sermon은 설교 자료"},
            "held_on": _DAY,
            "lyrics": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"title": {"type": "string"}, "text": {"type": "string", "description": "빈 줄마다 한 장"}},
                    "required": ["title", "text"],
                    "additionalProperties": False,
                },
            },
        },
        ["text"], False,
    ),
    _tool(
        "send_to_studio", "방송실로 보내기", "사람이 앱에서 '확인 완료'한 자막만 방송실로 보낸다. 확인 전이면 거절된다.",
        {"held_on": _DAY}, ["held_on"], False,
    ),
    _tool("check_delivery", "전달 결과 검사", "방송실에서 다시 읽은 자막의 장수와 글자가 원고와 같은지 본다.", {"held_on": _DAY}, ["held_on"], True),
]


class Tools:
    def __init__(self, server: Server, presenter: Presenter) -> None:
        self._server, self._presenter = server, presenter

    def run(self, name: str, given: dict[str, Any]) -> Any:
        """원고가 AI 회사로 전송될 수 있어, 앱에서 켜져 있는지 매번 먼저 확인한다. 확인하지 못하면 거절한다."""
        self._server.ask("GET", "/tools")
        return self._all()[name](given)

    def _all(self) -> dict[str, Callable[[dict[str, Any]], Any]]:
        ask = self._server.ask
        return {
            "list_captions": lambda _: [{"title": item.title, "library": item.library} for item in self._presenter.titles()],
            "read_order": lambda _: self._presenter.current_playlist() or "재생 중인 목록이 없습니다.",
            "find_song": lambda given: ask("GET", f"/songs?title={connection.quoted(given['title'])}"),
            "make_draft": lambda given: ask("POST", "/drafts", given),
            "send_to_studio": self._send,
            "check_delivery": lambda given: ask("GET", f"/result?held_on={connection.quoted(given['held_on'])}"),
        }

    def _send(self, given: dict[str, Any]) -> str:
        self._server.ask("POST", "/send", given)
        return "전달을 요청했습니다. 방송실 도우미가 처리합니다. 결과는 check_delivery로 확인해 주세요."


def _error(code: int, message: str, data: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, **({"data": data} if data else {})}}


def _problem(tool: dict[str, Any], given: Any) -> str | None:
    """바깥 모양만 확인한다. 값은 업무 서버가 다시 확인한다."""
    schema = tool["inputSchema"]
    if not isinstance(given, dict):
        return "arguments는 객체여야 합니다."
    if missing := [name for name in schema["required"] if name not in given]:
        return f"필요한 값이 없습니다: {', '.join(missing)}"
    if unknown := [name for name in given if name not in schema["properties"]]:
        return f"알 수 없는 값입니다: {', '.join(unknown)}"
    if wrong := [name for name in given if schema["properties"][name]["type"] == "string" and not isinstance(given[name], str)]:
        return f"글자로 적어 주세요: {', '.join(wrong)}"
    return None


def _call(tools: Tools, params: dict[str, Any]) -> dict[str, Any]:
    tool = next((each for each in TOOLS if each["name"] == params.get("name")), None)
    if tool is None:
        return _error(-32602, f"Unknown tool: {params.get('name')}")
    given = params.get("arguments") or {}
    try:
        if problem := _problem(tool, given):
            raise Failed(problem)
        found = tools.run(tool["name"], given)
        text, failed = found if isinstance(found, str) else json.dumps(found, ensure_ascii=False), False
    except Failed as failure:
        text, failed = str(failure), True
    return {"result": {"content": [{"type": "text", "text": text}], "isError": failed}}


def answer(tools: Tools, message: Any) -> dict[str, Any] | None:
    """메시지 하나의 답. 알림이면 None."""
    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        return {"jsonrpc": "2.0", "id": None, **_error(-32600, "Invalid Request")}
    if "id" not in message:
        return None
    params = message.get("params") or {}
    version = (params.get("_meta") or {}).get(_VERSION)
    if version is not None and version != MODERN:
        supported = {"supported": [MODERN, *LEGACY], "requested": version}
        return {"jsonrpc": "2.0", "id": message["id"], **_error(-32022, "Unsupported protocol version", supported)}
    body = _dispatch(tools, message["method"], params)
    if version == MODERN and "result" in body:
        body["result"] = {"resultType": "complete", **body["result"]}
        if message["method"] in ("server/discover", "tools/list"):
            body["result"].update(CACHE)
    return {"jsonrpc": "2.0", "id": message["id"], **body}


def _dispatch(tools: Tools, method: str, params: dict[str, Any]) -> dict[str, Any]:
    if method == "server/discover":
        return {
            "result": {
                "supportedVersions": [MODERN, *LEGACY],
                "capabilities": {"tools": {}},
                "_meta": {"io.modelcontextprotocol/serverInfo": INFO},
            }
        }
    if method == "initialize":
        wanted = params.get("protocolVersion")
        chosen = wanted if wanted in LEGACY else LEGACY[0]
        return {"result": {"protocolVersion": chosen, "capabilities": {"tools": {}}, "serverInfo": INFO}}
    if method == "ping":
        return {"result": {}}
    if method == "tools/list":
        return {"result": {"tools": TOOLS}}
    if method == "tools/call":
        return _call(tools, params)
    return _error(-32601, f"Method not found: {method}")


def serve(tools: Tools, source: TextIO, target: TextIO) -> None:
    for line in source:
        if not line.strip():
            continue
        found: dict[str, Any] | None
        try:
            message = json.loads(line)
        except ValueError:
            found = {"jsonrpc": "2.0", "id": None, **_error(-32700, "Parse error")}
        else:
            try:
                found = answer(tools, message)
            except Exception as error:
                print(repr(error), file=sys.stderr)
                found = {"jsonrpc": "2.0", "id": message.get("id"), **_error(-32603, "Internal error")}
        if found is not None:
            print(json.dumps(found, ensure_ascii=False), file=target, flush=True)


def main() -> None:
    try:
        config = connection.load()
    except Failed as failure:
        raise SystemExit(str(failure)) from None
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    serve(Tools(Server(config.server, config.token), ProPresenter(config.propresenter)), sys.stdin, sys.stdout)


if __name__ == "__main__":
    main()
