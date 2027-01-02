"""카메라로 얼굴 등록하기."""

from typing import Any

from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel

from app import capture
from app.db import Conn, log_access, log_view
from app.deps import ChurchNow, Db, Me, Refused, Services, today
from app.faces import FaceEngine, Image, Roster
from app.images import UnreadableImage, decode, pixels
from app.sync import load_roster

MAX_FRAME = 300_000
FRAME_PX = 960
"""장면은 화면에서 줄여 보낸다. 큰 그림을 보내도 이 크기로 줄인다."""


class FinishBody(BaseModel):
    sure: bool = False
    """닮은 아이가 있거나 지난 얼굴과 달라도, 선생님이 이 아이가 맞다고 확인했다."""
    partial: bool = False
    """빠진 방향이 있어도 지금까지 모은 것으로 저장한다."""


def read_frame(photo: UploadFile) -> Image:
    """장면은 저장하지 않고 계산한 뒤 버린다."""
    data = photo.file.read(MAX_FRAME + 1)
    if len(data) > MAX_FRAME:
        raise HTTPException(413, "카메라 장면이 너무 큽니다.")
    try:
        return pixels(decode(data, fit=FRAME_PX))
    except UnreadableImage:
        raise HTTPException(422, "카메라 장면을 열 수 없습니다.") from None


def faces_router(services: Services) -> APIRouter:
    router = APIRouter(prefix="/api/students/{student_id}/face")
    engine, cipher = services.engine, services.cipher
    desk = capture.Desk()

    def ready(conn: Conn, student_id: int) -> FaceEngine:
        if engine is None:
            raise HTTPException(503, "이 서버는 얼굴 인식이 꺼져 있습니다. 관리자가 켠 뒤에 촬영할 수 있습니다.")
        agreed = conn.execute(
            """select 1 from students s where s.id = %s and s.archived_on is null and (
                 exists (select from photo_consents c where c.student_id = s.id)
                 or exists (select from face_login_consents c where c.student_id = s.id))""",
            (student_id,),
        ).fetchone()
        if agreed is None:
            raise Refused("얼굴 사용 동의서를 먼저 등록해 주세요.")
        return engine

    def known(conn: Conn, model: str) -> Roster:
        return load_roster(conn, model, cipher, "photo") | load_roster(conn, model, cipher, "face")

    @router.post("/captures", status_code=201)
    def start(student_id: int, me: Me, conn: Db) -> dict[str, Any]:
        ready(conn, student_id)
        return {"id": desk.start(student_id, me.id), "need": capture.NEED}

    @router.post("/captures/{capture_id}/frames")
    def look(student_id: int, capture_id: str, photo: UploadFile, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        one = desk.find(capture_id, student_id, me.id)
        said = capture.look(one, ready(conn, student_id), read_frame(photo), church.faces)
        return {"say": said, "have": one.have(), "missing": one.missing(), "fit": one.fit}

    @router.post("/captures/{capture_id}/finish")
    def finish(student_id: int, capture_id: str, body: FinishBody, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """확실하면 저장하고, 아니면 까닭을 돌려준다. 저장하지 않은 촬영은 이어서 할 수 있다."""
        one, model = desk.find(capture_id, student_id, me.id), ready(conn, student_id).name
        shots = capture.steady(one.shots)
        have = {shot.pose for shot in shots}
        missing = [pose for pose in capture.POSES if pose not in have]
        if missing and not (body.partial and capture.enough(have)):
            unsteady = bool(one.shots) and not shots
            return {
                "result": "more", "missing": missing, "savable": capture.enough(have),
                "reasons": ["unsteady"] if unsteady else one.reasons(),
            }
        if not body.sure:
            others = known(conn, model)
            mine = others.pop(student_id, None)
            alike = capture.lookalikes(shots, others, church.faces)
            if alike:
                log_view(conn, me.id, "닮은 얼굴 조회", alike)
                names = conn.execute("select id, name from students where id = any(%s) order by name, id", (alike,)).fetchall()
                return {"result": "alike", "others": names}
            if mine and capture.likeness(shots, mine) < church.faces.ask:
                return {"result": "different"}
        chosen = capture.varied(shots)
        capture.save(conn, student_id, model, cipher, chosen, today(), church.faces)
        log_access(conn, me.id, "얼굴 등록", f"{student_id}:{len(chosen)}장{', 닮은 얼굴 확인' if body.sure else ''}", [student_id])
        desk.close(capture_id)
        return {"result": "saved", "again": capture.again(conn, model, today()).get(student_id, [])}

    return router
