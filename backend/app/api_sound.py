"""음향 도우미의 화면. 보는 것은 예배 준비와 같은 역할, 바꾸고 승인하는 것은 방송반과 관리자만 한다.

전체 볼륨, 마이크 전원, 스피커 설정을 바꾸는 주소는 만들지 않는다.
"""

from datetime import date
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import permissions, sound
from app.auth import Teacher
from app.config import Short
from app.db import log_access
from app.deps import Db, Me, module_on, now, today
from app.forms import BadValue, Refused


class ChannelBody(BaseModel):
    name: Short
    target_db: sound.Decibel | None = None


class NewChannelBody(ChannelBody):
    number: Annotated[int, Field(ge=1, le=128)]


class LevelBody(BaseModel):
    level_db: sound.Decibel


class SceneBody(BaseModel):
    part: Short
    name: Short


class ScenesBody(BaseModel):
    scenes: Annotated[list[SceneBody], Field(max_length=40)]


class SwitchBody(BaseModel):
    place: int


class BackupBody(BaseModel):
    made_on: date
    kept_at: Short


class RestoreBody(BaseModel):
    restored_on: date


class MoveBody(BaseModel):
    channel_id: int
    change_db: Annotated[float, Field(allow_inf_nan=False)]


def _viewer(me: Me) -> Teacher:
    if not permissions.has(me, "pastor", "homeroom", "events", "broadcast"):
        raise HTTPException(403, "교역자, 담임, 행사 담당, 방송반만 볼 수 있습니다.")
    return me


def _crew(me: Me) -> Teacher:
    if not permissions.has(me, "broadcast"):
        raise HTTPException(403, "방송반과 관리자만 사용할 수 있습니다.")
    return me


Viewer = Annotated[Teacher, Depends(_viewer)]
Crew = Annotated[Teacher, Depends(_crew)]


def _past(day: date) -> date:
    if day > today():
        raise BadValue("오늘이나 그 전의 날짜를 입력해 주세요.")
    return day


def sound_router() -> APIRouter:
    api = APIRouter(prefix="/api/sound", dependencies=[module_on("sound")])

    @api.get("")
    def read_sound(me: Viewer, conn: Db) -> dict[str, Any]:
        return sound.for_screen(conn, now()) | {"can_edit": permissions.has(me, "broadcast")}

    @api.post("/channels", status_code=201)
    def add_channel(body: NewChannelBody, me: Crew, conn: Db) -> dict[str, int]:
        try:
            row = conn.execute(
                "insert into sound_channels (number, name, target_db) values (%s, %s, %s) returning id", (body.number, body.name, body.target_db)
            ).fetchone()
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "이미 등록한 채널 번호입니다.") from None
        assert row is not None
        return {"id": row["id"]}

    @api.put("/channels/{channel_id}")
    def change_channel(channel_id: int, body: ChannelBody, me: Crew, conn: Db) -> dict[str, bool]:
        return _found(
            conn.execute("update sound_channels set name = %s, target_db = %s where id = %s", (body.name, body.target_db, channel_id)).rowcount
        )

    @api.delete("/channels/{channel_id}")
    def remove_channel(channel_id: int, me: Crew, conn: Db) -> dict[str, bool]:
        sound.hold(conn)
        if sound.service(conn, now()):
            raise Refused("예배 중에는 채널을 삭제할 수 없습니다.")
        return _found(conn.execute("delete from sound_channels where id = %s", (channel_id,)).rowcount)

    @api.put("/channels/{channel_id}/level")
    def write_level(channel_id: int, body: LevelBody, me: Crew, conn: Db) -> dict[str, bool]:
        """콘솔 화면에서 읽은 소리 크기. 연결부가 크기를 읽지 못하는 콘솔에서 쓴다."""
        return _found(
            conn.execute("update sound_channels set level_db = %s, level_at = %s where id = %s", (body.level_db, now(), channel_id)).rowcount
        )

    @api.put("/scenes")
    def save_scenes(body: ScenesBody, me: Crew, conn: Db) -> dict[str, bool]:
        sound.save_scenes(conn, [(scene.part, scene.name) for scene in body.scenes])
        return {"ok": True}

    @api.post("/switches", status_code=201)
    def switch(body: SwitchBody, me: Crew, conn: Db) -> dict[str, bool]:
        sound.switch(conn, body.place, me, today())
        return {"ok": True}

    @api.post("/backups", status_code=201)
    def add_backup(body: BackupBody, me: Crew, conn: Db) -> dict[str, int]:
        row = conn.execute(
            "insert into sound_backups (made_on, kept_at, teacher_id) values (%s, %s, %s) returning id", (_past(body.made_on), body.kept_at, me.id)
        ).fetchone()
        assert row is not None
        log_access(conn, me.id, "콘솔 백업 기록", str(row["id"]))
        return {"id": row["id"]}

    @api.post("/backups/{backup_id}/restored")
    def restored(backup_id: int, body: RestoreBody, me: Crew, conn: Db) -> dict[str, bool]:
        """백업으로 실제 복구해 본 날."""
        try:
            changed = conn.execute("update sound_backups set restored_on = %s where id = %s", (_past(body.restored_on), backup_id)).rowcount
        except psycopg.errors.CheckViolation:
            raise BadValue("백업한 날 이후의 날짜를 입력해 주세요.") from None
        return _found(changed)

    @api.post("/service", status_code=201)
    def begin(me: Crew, conn: Db) -> dict[str, bool]:
        sound.begin(conn, me, now())
        return {"ok": True}

    @api.delete("/service")
    def stop(me: Crew, conn: Db) -> dict[str, bool]:
        sound.stop(conn, now())
        return {"ok": True}

    @api.post("/moves", status_code=201)
    def approve(body: MoveBody, me: Crew, conn: Db) -> dict[str, int]:
        return {"id": sound.approve(conn, body.channel_id, body.change_db, me, now())}

    return api


def _found(changed: int) -> dict[str, bool]:
    if changed == 0:
        raise HTTPException(404, "찾을 수 없습니다. 화면을 새로 열어 주세요.")
    return {"ok": True}
