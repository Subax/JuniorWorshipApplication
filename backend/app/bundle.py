"""설정 파일. 다른 교회로 옮길 수 있는 설정만 담는다. 명단, 연결 키, 카카오 채널 정보, 계좌, AI 설정, 역할별 화면은 넣지 않는다."""

import base64
from typing import Annotated, Any, Literal

from pydantic import Field

from app import children, church_pictures, preferences
from app.config import Church, Short
from app.db import Conn
from app.forms import BadValue, Form

FORMAT: Literal["jw-settings/1"] = "jw-settings/1"
MAX_PICTURE = 5 * 1024 * 1024
NOT_MOVED = ("ai", "studio_ai", "screens")
"""다른 교회에서 외부 전송과 요금이 자동으로 시작되거나, 누가 무엇을 보는지 자동으로 바뀌지 않게 한다."""


class Picture(Form):
    kind: church_pictures.Kind
    body: str


class ChildField(Form):
    name: Short
    kind: Literal["text", "date", "choice"]
    choices: list[Short]


class Bundle(Form):
    format: Literal["jw-settings/1"]
    settings: dict[str, Any]
    pictures: Annotated[dict[str, Picture], Field(max_length=40)] = {}
    child_fields: Annotated[list[ChildField], Field(max_length=50)] = []


def export(conn: Conn, church: Church) -> dict[str, Any]:
    settings = preferences.values(church)
    settings["alerts"] = {"hour": church.alerts.hour, "texts": church.alerts.texts}
    settings["orders"] = {"keep_days": church.orders.keep_days, "auto_send": church.orders.auto_send}
    for key in NOT_MOVED:
        del settings[key]
    used = {item.picture for item in church.backgrounds} | ({church.logo} if church.logo else set())
    rows = conn.execute("select id, media_type, body from church_pictures where id = any(%s)", (list(used),)).fetchall()
    return {
        "format": FORMAT,
        "settings": settings,
        "pictures": {
            row["id"]: {
                "kind": "logo" if row["media_type"] == "image/png" else "background",
                "body": base64.b64encode(row["body"]).decode(),
            }
            for row in rows
        },
        "child_fields": [
            {"name": field["name"], "kind": field["kind"], "choices": field["choices"]} for field in children.custom_fields(conn)
        ],
    }


def load(conn: Conn, church: Church, bundle: Bundle, only: list[str] | None, teacher_id: int, apply: bool) -> list[dict[str, str]]:
    """바뀌는 항목의 목록. 모든 값을 먼저 확인하고, apply일 때만 저장한다."""
    keys = [key for key in preferences.SECTIONS if key in bundle.settings and key not in NOT_MOVED and (only is None or key in only)]
    pictures = {name: _picture(picture) for name, picture in bundle.pictures.items()}
    # 미리보기에서도 같은 방법으로 확인한다. 사진은 저장 지점까지 되돌린다.
    with conn.transaction(force_rollback=not apply):
        for name, (kind, data) in pictures.items():
            if church_pictures.put_back(conn, data, kind) != name:
                raise BadValue("설정 파일에 든 사진이 바뀌었습니다. 설정을 다시 내보내 그 파일을 사용해 주세요.")
        now = preferences.values(church)
        changed = []
        for key in keys:
            raw = bundle.settings[key]
            if key == "alerts" and isinstance(raw, dict):
                raw = {"channel_id": church.alerts.channel_id, "sender_phone": church.alerts.sender_phone, **raw}
            if key == "orders" and isinstance(raw, dict):
                # 받은 묶음의 계좌로 바뀌지 않게 한다.
                raw = {**raw, "bank": church.orders.bank, "number": church.orders.number, "holder": church.orders.holder}
            value = preferences.check(conn, church, key, raw)
            if value != now[key]:
                changed.append({"key": key, "name": preferences.SECTIONS[key].name})
                preferences.save(conn, church, key, raw, teacher_id)
        if only is None or "child_fields" in only:
            for field in bundle.child_fields:
                added = conn.execute(
                    "insert into child_fields (name, kind, choices) values (%s, %s, %s) on conflict (name) do nothing",
                    (field.name, field.kind, field.choices if field.kind == "choice" else []),
                )
                if added.rowcount:
                    changed.append({"key": "child_fields", "name": f"아이 문서의 '{field.name}' 칸"})
    return changed


def _picture(picture: Picture) -> tuple[church_pictures.Kind, bytes]:
    try:
        data = base64.b64decode(picture.body, validate=True)
    except ValueError:
        raise BadValue("설정 파일에 든 사진을 읽을 수 없습니다. 설정을 다시 내보내 그 파일을 사용해 주세요.") from None
    if len(data) > MAX_PICTURE:
        raise BadValue("설정 파일에 든 사진이 너무 큽니다.")
    return picture.kind, data
