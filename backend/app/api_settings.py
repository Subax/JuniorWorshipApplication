"""교회 설정과 외부 연결. 모두 관리자만 사용한다."""

from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Body, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, StringConstraints, ValidationError

from app import bundle, church_pictures, colors, connections, preferences
from app.db import Row, log_access
from app.deps import Admin, ChurchNow, Db, Services
from app.forms import BadValue
from app.images import UnreadableImage
from app.links import LinkFailed

MAX_PICTURE = 20 * 1024 * 1024


class ApprovalBody(BaseModel):
    template_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class KeysBody(BaseModel):
    values: dict[str, str]


class BundleBody(BaseModel):
    bundle: dict[str, Any]
    only: list[str] | None = None
    """가져올 항목. 비워 두면 모두 가져온다."""
    apply: bool = False


def _known(key: str) -> str:
    if key not in preferences.SECTIONS:
        raise HTTPException(404, "설정을 찾을 수 없습니다.")
    return key


def _service(name: str) -> str:
    if name not in connections.SERVICES:
        raise HTTPException(404, "연결할 서비스를 찾을 수 없습니다.")
    return name


def settings_router(services: Services) -> APIRouter:
    api = APIRouter(prefix="/api")
    base = services.settings

    @api.get("/settings")
    def read_settings(me: Admin, church: ChurchNow) -> dict[str, Any]:
        return {
            "values": preferences.values(church),
            "names": {key: section.name for key, section in preferences.SECTIONS.items()},
            "alert_states": preferences.alert_states(church),
            "alert_variables": preferences.ALERT_VARIABLES,
            "modules": preferences.MODULES,
        }

    @api.get("/settings/changes")
    def read_changes(me: Admin, conn: Db, key: str | None = None) -> list[Row]:
        return preferences.changes(conn, key)

    @api.post("/settings/changes/{change_id}/undo")
    def undo_change(change_id: int, me: Admin, conn: Db) -> dict[str, str]:
        key = preferences.undo(conn, change_id, me.id)
        if key is None:
            raise HTTPException(404, "변경 기록을 찾을 수 없습니다.")
        log_access(conn, me.id, "설정 복구", f"{key}:{change_id}")
        return {"key": key}

    @api.post("/settings/pictures", status_code=201)
    def add_picture(kind: church_pictures.Kind, photo: UploadFile, me: Admin, conn: Db) -> dict[str, str]:
        """사진만 올린다. 설정에 적용하기 전에는 화면에 나오지 않는다."""
        data = photo.file.read(MAX_PICTURE + 1)
        if len(data) > MAX_PICTURE:
            raise HTTPException(413, "20MB 이하의 사진을 선택해 주세요.")
        try:
            picture = church_pictures.add(conn, data, kind)
        except UnreadableImage:
            raise HTTPException(422, "사진 파일을 열 수 없습니다.") from None
        return {"id": picture, "url": f"/api/church/pictures/{picture}"}

    @api.get("/settings/pictures/{picture_id}/veil")
    def read_veil(picture_id: str, me: Admin, conn: Db, church: ChurchNow) -> dict[str, float]:
        """미리보기에서 사진을 덮는 농도."""
        row = conn.execute("select shade from church_pictures where id = %s", (picture_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "사진을 찾을 수 없습니다.")
        return {"veil": colors.veil(church.theme, row["shade"])}

    @api.get("/settings/export")
    def export(me: Admin, conn: Db, church: ChurchNow) -> dict[str, Any]:
        log_access(conn, me.id, "설정 묶음 내보내기")
        return bundle.export(conn, church)

    @api.post("/settings/import")
    def load(body: BundleBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """apply가 아니면 바뀌는 항목만 알려 준다."""
        try:
            given = bundle.Bundle.model_validate(body.bundle)
            changed = bundle.load(conn, church, given, body.only, me.id, body.apply)
        except (ValidationError, UnreadableImage):
            raise BadValue("주니어워십 앱에서 내보낸 설정 파일이 아닙니다.") from None
        if body.apply:
            log_access(conn, me.id, "설정 묶음 가져오기")
        return {"changes": changed, "applied": body.apply}

    @api.post("/settings/alerts/{name}/approve")
    def approve(name: str, body: ApprovalBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, bool]:
        if name not in preferences.ALERT_VARIABLES:
            raise HTTPException(404, "알림을 찾을 수 없습니다.")
        preferences.approve(conn, church, name, body.template_id, me.id)
        log_access(conn, me.id, "알림 문구 승인 등록", name)
        return {"ok": True}

    @api.post("/settings/{key}/preview")
    def preview(key: str, value: Annotated[Any, Body()], me: Admin, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """적용했을 때의 값. 저장하지 않는다."""
        return preferences.check(conn, church, _known(key), value)

    @api.put("/settings/{key}")
    def change(key: str, value: Annotated[Any, Body()], me: Admin, conn: Db, church: ChurchNow) -> dict[str, Any]:
        saved = preferences.save(conn, church, _known(key), value, me.id)
        log_access(conn, me.id, "설정 변경", key)
        return saved

    @api.get("/connections")
    def read_connections(me: Admin, conn: Db) -> dict[str, dict[str, Any]]:
        return connections.overview(conn, base)

    @api.put("/connections/{service}")
    def save_keys(service: str, body: KeysBody, me: Admin, conn: Db) -> dict[str, dict[str, Any]]:
        connections.save(conn, base, _service(service), body.values)
        log_access(conn, me.id, "연결 열쇠 저장", service)
        return connections.overview(conn, base)

    @api.delete("/connections/{service}")
    def remove_keys(service: str, me: Admin, conn: Db) -> dict[str, dict[str, Any]]:
        connections.remove(conn, _service(service))
        log_access(conn, me.id, "연결 열쇠 삭제", service)
        return connections.overview(conn, base)

    @api.post("/connections/{service}/check")
    def check_connection(service: str, me: Admin, conn: Db) -> dict[str, Any]:
        assert services.links is not None
        try:
            services.links.check(conn, _service(service))
        except LinkFailed as failure:
            return {"ok": False, "reason": str(failure)}
        return {"ok": True, "reason": None}

    return api


MAINTENANCE_PATHS = ("", "page.js", "page.css", "status", "version", "backups", "jobs", "schedule/cancel")
"""도우미에 있는 주소 전부. 다른 주소는 이 맥 안의 다른 기능으로 새지 않도록 전달하지 않는다."""

BY_COMMAND = "이 서버의 업데이트와 복원은 서버로 쓰는 맥에서 deploy/docker/jw.sh로 실행합니다. 백업은 매일 새벽에 자동으로 만듭니다."
"""Docker로 실행하는 서버(UPDATER_PORT=0). 앱이 자기를 실행하는 Docker를 다룰 수 있으면 맥 전체를 다룰 수 있어 연결하지 않는다."""


def maintenance_router(port: int) -> APIRouter:
    """업데이트 도우미로 전달한다. Caddy가 없는 개발 서버에서도 같은 주소를 쓰기 위한 길이며, 권한은 도우미가 확인한다."""
    api = APIRouter()

    @api.api_route("/maintenance/{path:path}", methods=["GET", "POST"])
    async def forward(path: str, request: Request) -> Response:
        if path not in MAINTENANCE_PATHS:
            raise HTTPException(404, "없는 주소입니다.")
        if not port:
            raise HTTPException(501, BY_COMMAND)
        headers = {name: request.headers[name] for name in ("cookie", "content-type") if name in request.headers}
        try:
            async with httpx.AsyncClient(timeout=60, trust_env=False) as http:
                answer = await http.request(
                    request.method, f"http://127.0.0.1:{port}/maintenance/{path}", content=await request.body(), headers=headers
                )
        except httpx.HTTPError:
            raise HTTPException(503, "업데이트 도우미가 실행 중이 아닙니다.") from None
        # 진행 상황을 볼 쿠키도 함께 전달한다.
        kept = {name: answer.headers[name] for name in ("content-type", "set-cookie") if name in answer.headers}
        return Response(answer.content, answer.status_code, kept)

    return api
