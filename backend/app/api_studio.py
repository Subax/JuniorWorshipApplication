"""방송실 도우미가 쓰는 주소와, 관리자가 도우미를 등록하는 주소.

도우미의 토큰으로는 이 파일의 /api/studio 주소만 열린다. 학생 정보와 선생님 화면은 열리지 않는다.
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app import captions, songs, sound, studio
from app.auth import LoginRefused
from app.config import Short
from app.db import Row, log_access
from app.deps import Address, Admin, ChurchNow, Db, module_on, now, today
from app.forms import Refused
from app.manuscript import Kind
from app.privacy import refuse_names

Name = Annotated[str, StringConstraints(max_length=300)]
Text = Annotated[str, StringConstraints(max_length=captions.MAX_TEXT)]
SENDER = "방송실 도우미"


class StudioBody(BaseModel):
    name: Short


class CodeBody(BaseModel):
    code: str = Field(max_length=20)


class TitleBody(BaseModel):
    uuid: Name
    title: Name
    library: Name


class PlaylistBody(BaseModel):
    name: Name
    items: Annotated[list[Name], Field(max_length=500)]


class StatusBody(BaseModel):
    propresenter: Name | None = None
    """프로그램과 버전. 연결되지 않으면 None."""
    problem: Name | None = None
    playlist: PlaylistBody | None = None
    library: Annotated[list[TitleBody], Field(max_length=20_000)] | None = None
    """None이면 지난번과 같다."""


class PresentationBody(BaseModel):
    title: Name
    uuid: Name
    slides: Annotated[list[Text], Field(max_length=1000)]


class FoundBody(BaseModel):
    presentations: Annotated[list[PresentationBody], Field(max_length=100)]


class MadeBody(BaseModel):
    name: Name | None = None
    problem: Name | None = None


class LyricsBody(BaseModel):
    title: Name
    text: Text


class DraftBody(BaseModel):
    text: Text
    kind: Kind | None = None
    held_on: date | None = None
    lyrics: Annotated[list[LyricsBody], Field(max_length=20)] = []
    """사용자가 보낸 가사. 보관함에 없는 곡에만 쓴다."""


class SendBody(BaseModel):
    held_on: date


def _studio(conn: Db, authorization: Annotated[str, Header()] = "") -> int:
    found = studio.who_is(conn, authorization.removeprefix("Bearer "))
    if found is None:
        raise HTTPException(401, "등록되지 않은 도우미입니다. 등록 번호로 다시 연결해 주세요.")
    return found


Studio = Annotated[int, Depends(_studio)]


def _tools_on(me: Studio, church: ChurchNow) -> int:
    if not church.studio_ai:
        raise HTTPException(403, "방송실 AI 도구가 꺼져 있습니다. 관리자가 앱 설정의 '방송실 맥'에서 켤 수 있습니다.")
    return me


AiTool = Annotated[int, Depends(_tools_on)]
"""전용 MCP 도구. 원고가 AI 회사로 전송될 수 있어 관리자가 켠 동안에만 열린다."""


def studio_router() -> APIRouter:
    api = APIRouter(prefix="/api/studio", dependencies=[module_on("captions", "sound")])
    captioning = APIRouter(dependencies=[module_on("captions")])

    @api.get("/devices")
    def read_devices(me: Admin, conn: Db) -> list[Row]:
        return studio.listed(conn)

    @api.post("/devices", status_code=201)
    def add_device(body: StudioBody, me: Admin, conn: Db) -> dict[str, Any]:
        studio_id = studio.add(conn, body.name)
        log_access(conn, me.id, "방송실 도우미 추가", str(studio_id))
        return {"id": studio_id, "code": studio.new_code(conn, studio_id)}

    @api.post("/devices/{studio_id}/code")
    def renew_code(studio_id: int, me: Admin, conn: Db) -> dict[str, str]:
        code = studio.new_code(conn, studio_id)
        if code is None:
            raise HTTPException(404, "방송실 도우미를 찾을 수 없습니다.")
        return {"code": code}

    @api.delete("/devices/{studio_id}")
    def disconnect(studio_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        if conn.execute("delete from studios where id = %s", (studio_id,)).rowcount == 0:
            raise HTTPException(404, "방송실 도우미를 찾을 수 없습니다.")
        log_access(conn, me.id, "방송실 도우미 연결 해제", str(studio_id))
        return {"ok": True}

    @api.post("/register")
    def register(body: CodeBody, address: Address, conn: Db) -> dict[str, str]:
        try:
            return {"token": studio.register(conn, body.code, address)}
        except LoginRefused as refusal:
            conn.commit()
            raise HTTPException(401, str(refusal)) from None

    @captioning.put("/status")
    def report(body: StatusBody, me: Studio, conn: Db) -> dict[str, bool]:
        titles = None if body.library is None else [studio.Title(**item.model_dump()) for item in body.library]
        studio.report(conn, me, body.propresenter, body.problem, body.playlist.model_dump() if body.playlist else None, titles)
        if titles is not None:
            captions.link_songs(conn, today())
        return {"ok": True}

    @captioning.get("/work")
    def read_work(me: Studio, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """지금 전달할 한 주의 글 파일. 주일 예배 시간에는 비어 있다."""
        ends = studio.pause_ends(now(), church.worship_starts_at, church.captions.service_minutes)
        found = None if ends else studio.next_delivery(conn, now())
        week = captions.view(conn, found["held_on"], church.captions) if found else None
        # 확인 완료한 뒤에 확인할 곳이 새로 생겼으면 사람이 살펴볼 때까지 보내지 않는다.
        if found is None or week is None or week["confirmed"] is None:
            return {"paused_until": ends, "delivery": None}
        files = [{name: file[name] for name in ("title", "name", "text")} for file in captions.files(conn, found["held_on"])]
        return {"paused_until": None, "delivery": {**found, "files": files}}

    def ongoing(conn: Db, church: ChurchNow, held_on: date, revision: int) -> None:
        if studio.pause_ends(now(), church.worship_starts_at, church.captions.service_minutes):
            raise Refused("예배 시간에는 자동 전달을 멈춥니다.")
        if not studio.current(conn, held_on, revision):
            raise Refused("그사이 원고가 바뀌었습니다. 새 일감을 받아 주세요.")

    @captioning.post("/work/{held_on}/{revision}/found")
    def compare(held_on: date, revision: int, body: FoundBody, me: Studio, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """방송실에서 다시 읽은 글을 비교한다. 모두 같을 때만 만들 재생 목록을 돌려준다."""
        ongoing(conn, church, held_on, revision)
        files = captions.files(conn, held_on)
        results = studio.compare(files, [item.model_dump() for item in body.presentations])
        same = studio.record(conn, held_on, revision, results)
        return {
            "same": same,
            "waiting": [result["title"] for result in results if result["state"] == "missing"],
            "different": [result["title"] for result in results if result["state"] == "different"],
            "playlist": captions.playlist(conn, held_on, church.ministry, files, results) if same else None,
        }

    @captioning.post("/work/{held_on}/{revision}/playlist")
    def finish(held_on: date, revision: int, body: MadeBody, me: Studio, conn: Db, church: ChurchNow) -> dict[str, bool]:
        ongoing(conn, church, held_on, revision)
        studio.finish(conn, held_on, revision, body.name, body.problem)
        return {"ok": True}

    # 아래는 전용 MCP 도구가 쓰는 주소다. 확인 완료는 사람만 할 수 있어 여기에 없다.

    @captioning.get("/tools")
    def tools_allowed(me: AiTool) -> dict[str, bool]:
        """방송실 맥에서만 처리하는 도구도 먼저 여기에서 허용 여부를 확인한다."""
        return {"on": True}

    @captioning.get("/songs")
    def find_song(title: Name, me: AiTool, conn: Db) -> dict[str, Any]:
        found = songs.candidates(title, songs.library(conn))
        return {"title": title, "missing": not found, "candidates": found}

    @captioning.post("/drafts", status_code=201)
    def make_draft(body: DraftBody, me: AiTool, conn: Db, church: ChurchNow) -> dict[str, Any]:
        warning = refuse_names(conn, body.text, *(item.text for item in body.lyrics))
        held_on = captions.receive(conn, body.text, body.kind, body.held_on, SENDER, today())
        unused = captions.add_lyrics(conn, held_on, [(item.title, item.text) for item in body.lyrics])
        week = captions.view(conn, held_on, church.captions)
        assert week is not None
        return {
            "held_on": held_on,
            "state": week["state"],
            "slides": len(week["slides"]),
            "songs": [{name: song[name] for name in ("title", "how", "linked", "candidates")} for song in week["songs"]],
            "checks": [f"{check['where']}: {check['reason']}" for check in week["checks"] if not check["done"]],
            "unused_lyrics": unused,
            "warning": warning,
            "next": "사람이 앱에서 확인할 곳을 살펴보고 '확인 완료'를 눌러야 방송실로 보낼 수 있습니다.",
        }

    @captioning.post("/send")
    def send(body: SendBody, me: AiTool, conn: Db, church: ChurchNow) -> dict[str, bool]:
        captions.send(conn, body.held_on, None, church.captions)
        return {"ok": True}

    @captioning.get("/result")
    def read_result(held_on: date, me: AiTool, conn: Db, church: ChurchNow) -> dict[str, Any]:
        week = captions.view(conn, held_on, church.captions)
        if week is None:
            raise HTTPException(404, "이 주일의 원고가 아직 없습니다.")
        return {"held_on": held_on, "state": week["state"], "confirmed": week["confirmed"] is not None, "delivery": week["delivery"]}

    @api.post("/sound", dependencies=[module_on("sound")])
    def report_sound(body: sound.Report, me: Studio, conn: Db) -> dict[str, Any]:
        """콘솔의 볼륨을 알리고, 승인된 조절 하나를 받아 간다."""
        return sound.report(conn, me, body, now())

    api.include_router(captioning)
    return api
