from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Cookie, FastAPI, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field, StringConstraints

from app import attendance, auth, devices, gallery, guard, permissions, pictures, screens, students, studio, tablet_pin, talents
from app.albums import AlbumClosed
from app.api_ai import ai_router
from app.api_albums import album_closed, album_router, guardian_router
from app.api_calendar import calendar_router
from app.api_captions import captions_router, manuscript_router
from app.api_care import care_router, weekly_router
from app.api_children import bad_value, changed, children_router
from app.api_cover import cover_router
from app.api_discussions import discussion_router
from app.api_drive import drive_router
from app.api_event_steps import event_steps_router
from app.api_events import event_router
from app.api_inbox import inbox_router
from app.api_kakao import kakao_router
from app.api_lesson import lesson_router
from app.api_logins import Door, logins_router
from app.api_orders import orders_router
from app.api_safety import safety_router
from app.api_settings import maintenance_router, settings_router
from app.api_signups import signups_router, tablet_router
from app.api_sound import sound_router
from app.api_students import check_grade, students_router
from app.api_studio import studio_router
from app.api_teachers import teachers_router
from app.api_tablet import unlock_router
from app.api_team import team_router
from app.api_wiki import wiki_router
from app.auth import LoginRefused
from app.children import Changed
from app.config import Settings
from app.db import Conn, Row, log_access, log_view
from app.deps import Account, Address, Admin, ChurchNow, Db, Me, MyClasses, Refused, Services, now, today
from app.discussion_ai import discussion_ai_router
from app.faces import EmbeddingCipher, Face, FaceEngine, match_faces
from app.forms import BadValue
from app.folders import Activity, FolderNameError, upcoming_sunday
from app.images import PhotoStore, Size, UnreadableImage, decode, pixels
from app.links import Links
from app.pictures import Gate, Pictures
from app.sources import SourceError
from app.students import CONSENT_TABLES, ConsentKind
from app.sync import load_roster, save_activity

COOKIE = "jw_session"
MAX_FACE_UPLOAD = 20 * 1024 * 1024

Ticket = Annotated[str | None, Header()]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class PasswordBody(BaseModel):
    password: str = Field(max_length=200)


class PinBody(BaseModel):
    pin: tablet_pin.Pin


class DeviceBody(BaseModel):
    name: Name


class CodeBody(BaseModel):
    code: str = Field(max_length=20)


class ActivityBody(BaseModel):
    held_on: date
    name: Name


class StudentBody(BaseModel):
    name: Name
    grade: int
    consent_signed_on: date
    newcomer: bool = False


class AttendanceBody(BaseModel):
    held_on: date
    state: attendance.State | None
    """None이면 미입력."""
    before: attendance.State | None = None
    """보내면 지금 값이 이것과 같을 때만 저장한다. 다르면 409와 지금 값을 돌려준다."""


class ArriveBody(BaseModel):
    student_id: int


class EnterBody(BaseModel):
    student_id: int
    pictures: Pictures | None = None


class PicturesBody(BaseModel):
    pictures: Pictures


class GrantBody(BaseModel):
    target: Annotated[
        talents.Everyone | talents.Grade | talents.OneStudent, Field(discriminator="kind")
    ]
    amount: int = Field(ge=1, le=1000)
    reason: Name


class SpendBody(BaseModel):
    student_id: int
    amount: int = Field(ge=1, le=100_000)


class ConsentBody(BaseModel):
    signed_on: date


class TagBody(BaseModel):
    student_id: int
    present: bool | None
    """None이면 '확인할 사진'으로 되돌린다."""


def _find_faces(photo: UploadFile, engine: FaceEngine, view_px: int) -> list[Face]:
    """올린 사진은 저장하지 않고 얼굴만 찾은 뒤 버린다."""
    data = photo.file.read(MAX_FACE_UPLOAD + 1)
    if len(data) > MAX_FACE_UPLOAD:
        raise HTTPException(413, "20MB 이하의 사진이 필요합니다.")
    try:
        image = decode(data, fit=view_px)
    except UnreadableImage:
        raise HTTPException(422, "사진 파일을 열 수 없습니다.") from None
    return engine.find(pixels(image))


def make_services(settings: Settings, links: Links | None, engine: FaceEngine | None) -> Services:
    church = settings.church
    return Services(
        settings=settings,
        store=PhotoStore(settings.data_dir, church.view_px, church.thumb_px),
        cipher=EmbeddingCipher(settings.face_key),
        engine=engine,
        links=links,
    )


def create_app(
    settings: Settings,
    pool: ConnectionPool[Conn],
    links: Links,
    engine: FaceEngine | None,
    static_dir: Path | None = None,
) -> FastAPI:
    services = make_services(settings, links, engine)
    gate = Gate(settings.face_key)
    store, cipher = services.store, services.cipher
    view_px = settings.church.view_px
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.pool = pool
    app.state.church = settings.church
    app.state.settings = settings

    def signed_in(request: Request) -> bool:
        session, helper = request.cookies.get(COOKIE), request.headers.get("authorization", "")
        with pool.connection() as conn:
            return bool(session and auth.who_is(conn, session) or helper and studio.who_is(conn, helper.removeprefix("Bearer ")))

    guard.protect(app, guard.work_rules(settings), signed_in)
    api = APIRouter(prefix="/api")

    app.add_exception_handler(AlbumClosed, album_closed)
    app.add_exception_handler(RequestValidationError, guard.invalid)
    app.add_exception_handler(psycopg.DataError, guard.invalid)
    app.add_exception_handler(Changed, changed)
    app.add_exception_handler(BadValue, bad_value)

    @app.exception_handler(FolderNameError)
    def folder_name_error(_: Request, error: FolderNameError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 422)

    @app.exception_handler(Refused)
    def refused(_: Request, error: Refused) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(SourceError)
    def source_error(_: Request, error: SourceError) -> JSONResponse:
        return JSONResponse({"detail": f"{error}. 잠시 후 다시 시도해 주세요."}, 502)

    @app.exception_handler(psycopg.errors.ForeignKeyViolation)
    def missing_reference(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse({"detail": "학생을 찾을 수 없거나 사진 분류 동의가 없습니다."}, 409)

    def start_session(response: Response, token: str, days: int = auth.SESSION_DAYS) -> None:
        response.set_cookie(
            COOKIE,
            token,
            max_age=days * 86400,
            httponly=True,
            samesite="strict",
            secure=settings.secure_cookies,
        )

    door = Door(settings, start_session)

    def admit(account: Account, student_id: int, ticket: str | None) -> None:
        """태블릿에서는 얼굴이나 그림으로 본인을 확인한 뒤에만 학생 기능을 연다."""
        if account.role == "tablet" and not gate.admits(student_id, ticket):
            raise HTTPException(403, "처음 화면에서 다시 시작해 주세요.")

    @api.post("/logout")
    def log_out(response: Response, conn: Db, jw_session: Annotated[str | None, Cookie()] = None) -> dict[str, bool]:
        if jw_session:
            auth.log_out(conn, jw_session)
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @api.post("/student-screen")
    def open_student_screen(account: Account, conn: Db, jw_session: Annotated[str, Cookie()]) -> dict[str, bool]:
        auth.open_student_screen(conn, jw_session)
        return {"ok": True}

    @api.post("/student-screen/leave")
    def leave_student_screen(
        body: tablet_pin.Secret, account: Account, response: Response, conn: Db, jw_session: Annotated[str, Cookie()]
    ) -> dict[str, bool]:
        try:
            if body.pin is not None:
                token = tablet_pin.leave(conn, jw_session, body.pin)
            else:
                token = auth.leave_student_screen(conn, jw_session, body.password or "")
        except LoginRefused as refusal:
            conn.commit()
            raise HTTPException(401, str(refusal)) from None
        start_session(response, token)
        return {"ok": True}

    @api.get("/tablet/pin")
    def read_pin_state(account: Account, conn: Db, jw_session: Annotated[str, Cookie()]) -> dict[str, bool]:
        """태블릿이 공용 비밀번호와 개인 비밀번호 중 무엇을 물을지 정한다."""
        return tablet_pin.state(conn, jw_session)

    @api.get("/tablet-pin")
    def read_pin(me: Admin, conn: Db) -> dict[str, Any]:
        return tablet_pin.shown(conn)

    @api.put("/tablet-pin")
    def choose_pin(body: PinBody, me: Admin, conn: Db) -> dict[str, bool]:
        tablet_pin.choose(conn, body.pin)
        log_access(conn, me.id, "태블릿 공용 비밀번호 변경")
        return {"ok": True}

    @api.delete("/tablet-pin")
    def stop_pin(me: Admin, conn: Db) -> dict[str, bool]:
        tablet_pin.choose(conn, None)
        log_access(conn, me.id, "태블릿 공용 비밀번호 사용 중지")
        return {"ok": True}

    @api.get("/me")
    def read_me(account: Account, request: Request, response: Response, conn: Db, jw_session: Annotated[str, Cookie()]) -> dict[str, Any]:
        if account.dedicated:
            auth.keep_device(conn, jw_session)
            start_session(response, jw_session, auth.DEVICE_DAYS)
        door.keep(conn, request, response, account, jw_session)
        return asdict(account) | {"closed": sorted(screens.closed_to(account, screens.hidden(conn)))}

    @api.get("/devices")
    def read_devices(me: Admin, conn: Db) -> list[Row]:
        return devices.connected(conn)

    @api.post("/devices", status_code=201)
    def add_device(body: DeviceBody, me: Admin, conn: Db) -> dict[str, Any]:
        device_id = devices.add(conn, body.name)
        log_access(conn, me.id, "태블릿 추가", str(device_id))
        return {"id": device_id, "code": devices.new_code(conn, device_id)}

    @api.post("/devices/register")
    def register_device(body: CodeBody, address: Address, response: Response, conn: Db) -> dict[str, bool]:
        try:
            token = devices.register(conn, body.code, address)
        except LoginRefused as refusal:
            conn.commit()
            raise HTTPException(401, str(refusal)) from None
        start_session(response, token, auth.DEVICE_DAYS)
        return {"ok": True}

    @api.post("/devices/{device_id}/code")
    def renew_device_code(device_id: int, me: Admin, conn: Db) -> dict[str, str]:
        if not devices.exists(conn, device_id):
            raise HTTPException(404, "태블릿을 찾을 수 없습니다.")
        return {"code": devices.new_code(conn, device_id)}

    @api.delete("/devices/{device_id}")
    def disconnect_device(device_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        if not devices.exists(conn, device_id):
            raise HTTPException(404, "태블릿을 찾을 수 없습니다.")
        devices.disconnect(conn, device_id)
        log_access(conn, me.id, "태블릿 연결 해제", str(device_id))
        return {"ok": True}

    @api.get("/gallery")
    def read_groups(by: gallery.By, me: Me, conn: Db) -> list[Row]:
        found = gallery.groups(conn, by)
        if by is gallery.By.PERSON:
            log_view(conn, me.id, "사진 속 아이 목록 조회", [int(group["key"]) for group in found])
        return found

    @api.get("/photos")
    def read_photos(
        by: gallery.By, key: str, me: Me, conn: Db, offset: Annotated[int, Query(ge=0)] = 0
    ) -> list[Row]:
        if by is gallery.By.PERSON and key.isdecimal():
            log_view(conn, me.id, "학생 사진 조회", [int(key)])
        else:
            log_view(conn, me.id, "사진 목록 조회", [], f"{by}:{key[:100]}")
        return gallery.photos(conn, by, key, offset)

    @api.get("/photos/{photo_id}")
    def read_photo(photo_id: int, me: Me, conn: Db) -> Row:
        found = gallery.photo(conn, photo_id)
        if found is None:
            raise HTTPException(404, "사진을 찾을 수 없습니다.")
        log_view(conn, me.id, "사진 조회", [person["id"] for person in found["people"]], str(photo_id))
        return found

    @api.get("/photos/{photo_id}/{size}.jpg")
    def read_image(photo_id: int, size: Size, me: Me, conn: Db) -> FileResponse:
        if conn.execute("select 1 from shown_photos where id = %s", (photo_id,)).fetchone() is None:
            raise HTTPException(404, "사진을 찾을 수 없습니다.")
        if size == "view":
            log_view(conn, me.id, "사진 조회", gallery.people(conn, photo_id), str(photo_id))
        else:  # 목록에 한꺼번에 나오므로 사진마다 남기지 않고, 본 사람과 시각만 1분에 한 번 남긴다.
            log_view(conn, me.id, "작은 사진 조회", [])
        return FileResponse(store.path(photo_id, size))

    @api.post("/photos/{photo_id}/people")
    def tag_person(photo_id: int, body: TagBody, me: Me, conn: Db) -> Row:
        gallery.tag(conn, photo_id, body.student_id, body.present)
        action = {True: "사진 인물 확인", False: "사진 인물 제외", None: "사진 인물 확인 취소"}[body.present]
        log_access(conn, me.id, action, f"{photo_id}:{body.student_id}", [body.student_id])
        return read_photo(photo_id, me, conn)

    @api.get("/review")
    def read_review(me: Me, conn: Db) -> list[Row]:
        found = gallery.to_review(conn)
        log_view(conn, me.id, "확인할 사진 조회", [row["student_id"] for row in found])
        return found

    @api.get("/upload")
    def read_upload(me: Me, conn: Db) -> dict[str, Any]:
        """사진을 올릴 폴더와 확인이 필요한 파일."""
        counts = conn.execute(
            """select count(*) filter (where state = 'new')::int as waiting,
                      count(*) filter (where state = 'failed')::int as failed
               from photos where missing_since is null"""
        ).fetchone()
        return {
            "connected": links.photos(conn) is not None,
            "sunday": Activity(upcoming_sunday(today()), None).folder_name,
            "folders": conn.execute(
                "select folder_name, drive_link from activities where drive_link is not null and held_on >= %s order by held_on desc",
                (today() - timedelta(days=28),),
            ).fetchall(),
            "issues": conn.execute("select name, reason, drive_link from drive_issues order by name").fetchall(),
            "sync": conn.execute("select finished_at, error from sync_status").fetchone(),
            "counts": counts,
        }

    @api.post("/activities", status_code=201)
    def add_activity(body: ActivityBody, me: Me, conn: Db) -> dict[str, Any]:
        source = links.photos(conn)
        if source is None:
            raise HTTPException(503, "구글 드라이브가 아직 연결되지 않았습니다.")
        activity = Activity(body.held_on, body.name)
        # 같은 이름을 두 번 눌러도 드라이브 폴더가 하나만 생기도록 잠근다.
        conn.execute("select pg_advisory_xact_lock(7312)")
        folders = source.list_folder(None).folders
        folder = next((f for f in folders if f.name == activity.folder_name), None)
        if folder is None:
            folder = source.create_folder(activity.folder_name)
        save_activity(conn, activity, folder.link)
        return {"folder_name": activity.folder_name, "drive_link": folder.link}

    @api.post("/photos/retry-failed")
    def retry_failed(me: Me, conn: Db) -> dict[str, bool]:
        conn.execute("update photos set state = 'new', attempts = 0 where state = 'failed'")
        return {"ok": True}

    @api.post("/faces/rescan")
    def rescan(me: Me, conn: Db) -> dict[str, bool]:
        conn.execute("update photos set scanned_with = null")
        return {"ok": True}

    @api.get("/students")
    def read_students(me: Me, conn: Db, mine: MyClasses) -> list[Row]:
        found = conn.execute(
            """select s.id, s.name, %s - s.first_grade_year + 1 as grade, c.signed_on as photo_consent, l.signed_on as face_consent,
                      s.class_id, k.name as class_name,
                      coalesce(s.class_id = any(%s), false) as mine,
                      exists (select 1 from picture_passwords w where w.student_id = s.id) as pictures,
                      (select count(*)::int from face.templates f
                        where f.student_id = s.id and f.model = coalesce(%s, f.model)) as faces
               from students s left join photo_consents c on c.student_id = s.id
                    left join face_login_consents l on l.student_id = s.id
                    left join classes k on k.id = s.class_id
               where s.archived_on is null order by grade, s.name, s.id""",
            (today().year, mine, engine.name if engine else None),
        ).fetchall()
        log_view(conn, me.id, "학생 명단 조회", [student["id"] for student in found])
        return found

    @api.post("/students", status_code=201)
    def add_student(body: StudentBody, me: Me, conn: Db, church: ChurchNow) -> dict[str, int]:
        check_grade(church, body.grade)
        if body.consent_signed_on > today():
            raise HTTPException(422, "서명 날짜는 오늘까지만 입력이 가능합니다.")
        row = conn.execute(
            "insert into students (name, first_grade_year, consent_signed_on) values (%s, %s, %s) returning id",
            (body.name, today().year - body.grade + 1, body.consent_signed_on),
        ).fetchone()
        assert row is not None
        if body.newcomer:
            conn.execute("insert into newcomers (student_id, since) values (%s, %s)", (row["id"], today()))
        log_access(conn, me.id, "학생 등록", str(row["id"]), [row["id"]])
        return {"id": row["id"]}

    @api.put("/students/{student_id}/consents/{kind}")
    def give_consent(student_id: int, kind: ConsentKind, body: ConsentBody, me: Me, conn: Db) -> dict[str, bool]:
        if body.signed_on > today():
            raise HTTPException(422, "서명 날짜는 오늘까지만 입력이 가능합니다.")
        conn.execute(
            f"""insert into {CONSENT_TABLES[kind]} (student_id, signed_on) values (%s, %s)
                on conflict (student_id) do update set signed_on = excluded.signed_on""",
            (student_id, body.signed_on),
        )
        log_access(conn, me.id, f"동의 기록 {kind}", str(student_id), [student_id])
        return {"ok": True}

    @api.delete("/students/{student_id}/consents/{kind}")
    def withdraw_consent(student_id: int, kind: ConsentKind, me: Admin, conn: Db) -> dict[str, bool]:
        students.withdraw(conn, student_id, kind)
        log_access(conn, me.id, f"동의 철회 {kind}", str(student_id), [student_id])
        return {"ok": True}

    @api.post("/students/{student_id}/face")
    def register_face(student_id: int, photo: UploadFile, me: Me, conn: Db, church: ChurchNow) -> dict[str, bool]:
        if engine is None:
            raise HTTPException(503, "얼굴 인식이 아직 설정되지 않았습니다.")
        agreed = conn.execute(
            """select student_id from photo_consents where student_id = %(id)s
               union select student_id from face_login_consents where student_id = %(id)s""",
            {"id": student_id},
        ).fetchone()
        if agreed is None:
            raise HTTPException(409, "얼굴 사용 동의서 접수가 먼저 필요합니다.")
        faces = _find_faces(photo, engine, view_px)
        if not faces:
            raise HTTPException(422, "얼굴을 찾지 못했습니다. 밝은 곳에서 정면을 보고 다시 찍어 주세요.")
        if len(faces) > 1:
            raise HTTPException(422, f"얼굴이 {len(faces)}명 보입니다. 한 명만 나오게 다시 찍어 주세요.")
        conn.execute(
            "insert into face.templates (student_id, model, embedding, expires_on) values (%s, %s, %s, %s)",
            (
                student_id,
                engine.name,
                cipher.seal(faces[0].embedding),
                today() + timedelta(days=church.faces.template_days),
            ),
        )
        log_access(conn, me.id, "얼굴 등록", str(student_id), [student_id])
        return {"ok": True}

    @api.put("/students/{student_id}/pictures")
    def set_pictures(student_id: int, body: PicturesBody, me: Me, conn: Db) -> dict[str, bool]:
        pictures.save(conn, student_id, body.pictures)
        log_access(conn, me.id, "그림 비밀번호 등록", str(student_id), [student_id])
        return {"ok": True}

    @api.delete("/students/{student_id}/pictures")
    def clear_pictures(student_id: int, me: Me, conn: Db) -> dict[str, bool]:
        pictures.remove(conn, student_id)
        log_access(conn, me.id, "그림 비밀번호 삭제", str(student_id), [student_id])
        return {"ok": True}

    @api.get("/attendance")
    def read_attendance(held_on: date, me: Me, conn: Db, church: ChurchNow) -> list[Row]:
        mine = permissions.my_classes(conn, me, held_on if held_on == today() and "roster" in church.modules else None)
        found = attendance.sheet(conn, held_on, church.grades, mine)
        log_view(conn, me.id, "출석 조회", [student["id"] for student in found], held_on.isoformat())
        return found

    @api.put("/attendance/{student_id}")
    def correct_attendance(student_id: int, body: AttendanceBody, me: Me, conn: Db) -> dict[str, bool]:
        if body.held_on > today():
            raise HTTPException(422, "앞으로의 날짜에는 출석을 기록할 수 없습니다.")
        if "before" in body.model_fields_set:
            attendance.expect(conn, student_id, body.held_on, "state", body.before, body.state)
        attendance.correct(conn, student_id, body.held_on, body.state)
        log_access(conn, me.id, "출석 수정", f"{student_id}:{body.held_on}:{body.state or '미입력'}", [student_id])
        return {"ok": True}

    @api.get("/talents")
    def read_talents(me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        wallets = talents.wallets(conn, today().year, church.grades)
        log_view(conn, me.id, "달란트 조회", [wallet["id"] for wallet in wallets])
        return {
            "wallets": wallets,
            "recent": talents.recent(conn),
            "presets": church.talents,
            "amounts": church.talent_amounts,
        }

    @api.post("/talents/grants", status_code=201)
    def grant_talents(body: GrantBody, me: Me, conn: Db, church: ChurchNow) -> talents.Receipt:
        return talents.grant(conn, body.target, body.amount, body.reason, me.id, today().year, church.grades)

    @api.post("/talents/spend", status_code=201)
    def spend_talents(body: SpendBody, me: Me, conn: Db) -> talents.Receipt:
        return talents.spend(conn, body.student_id, body.amount, me.id)

    @api.post("/talents/batches/{batch_id}/cancel")
    def cancel_talents(batch_id: int, me: Me, conn: Db) -> dict[str, bool]:
        talents.cancel(conn, batch_id)
        log_access(conn, me.id, "달란트 취소", str(batch_id))
        return {"ok": True}

    @api.get("/tablet/students")
    def read_tablet_students(grade: int, account: Account, conn: Db) -> list[Row]:
        found = conn.execute(
            """select s.id, s.name, w.student_id is not null as pictures
               from students s left join picture_passwords w on w.student_id = s.id
               where s.first_grade_year = %s and s.archived_on is null order by s.name, s.id""",
            (today().year - grade + 1,),
        ).fetchall()
        log_view(conn, account.id, "태블릿 명단 조회", [student["id"] for student in found], str(grade))
        return found

    @api.post("/tablet/identify")
    def identify(photo: UploadFile, account: Account, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """확실할 때만 학생을 돌려준다. 쌍둥이처럼 애매하면 이름 선택으로 넘어간다."""
        if engine is None:
            raise HTTPException(503, "얼굴 인식이 아직 설정되지 않았습니다.")
        # 가장 가까운 얼굴만 본다. 뒤에 서 있는 친구로 인증되지 않아야 한다.
        nearest = max(_find_faces(photo, engine, view_px), key=lambda face: face.box[2] * face.box[3], default=None)
        if nearest is None:
            return {"seen": "nobody", "student": None, "ticket": None}
        if nearest.box[2] < church.faces.near:
            return {"seen": "far", "student": None, "ticket": None}
        found = match_faces([nearest], load_roster(conn, engine.name, cipher, "face"), church.faces).auto
        if not found:
            return {"seen": "stranger", "student": None, "ticket": None}
        log_access(conn, account.id, "얼굴 인증", str(found[0].student_id), [found[0].student_id])
        return {
            "seen": "student",
            "student": conn.execute("select id, name from students where id = %s", (found[0].student_id,)).fetchone(),
            "ticket": gate.issue(found[0].student_id),
        }

    @api.post("/tablet/enter")
    def enter(body: EnterBody, account: Account, conn: Db) -> dict[str, str]:
        if conn.execute("select 1 from students where id = %s and archived_on is null", (body.student_id,)).fetchone() is None:
            raise HTTPException(404, "학생을 찾을 수 없습니다.")
        if not pictures.check(conn, body.student_id, body.pictures, now()):
            conn.commit()
            raise HTTPException(403, "그림이 달라요. 다시 눌러 볼까요?")
        return {"ticket": gate.issue(body.student_id)}

    @api.post("/tablet/arrive")
    def arrive(body: ArriveBody, account: Account, conn: Db, church: ChurchNow, x_ticket: Ticket = None) -> dict[str, bool]:
        admit(account, body.student_id, x_ticket)
        return {"late": attendance.arrive(conn, body.student_id, now(), church.worship_starts_at)}

    @api.get("/tablet/talents/{student_id}")
    def read_waiting_talents(student_id: int, account: Account, conn: Db, x_ticket: Ticket = None) -> dict[str, Any]:
        admit(account, student_id, x_ticket)
        log_view(conn, account.id, "태블릿 달란트 조회", [student_id])
        return talents.waiting(conn, student_id)

    @api.post("/tablet/talents/{student_id}/claim")
    def claim_talents(student_id: int, account: Account, conn: Db, x_ticket: Ticket = None) -> dict[str, Any]:
        admit(account, student_id, x_ticket)
        talents.claim(conn, student_id)
        return talents.waiting(conn, student_id)

    app.include_router(api)
    app.include_router(team_router())
    app.include_router(inbox_router())
    app.include_router(teachers_router())
    app.include_router(students_router(links))
    app.include_router(children_router())
    app.include_router(settings_router(services))
    app.include_router(maintenance_router(settings.updater_port))
    app.include_router(album_router(services))
    app.include_router(guardian_router(services))
    app.include_router(event_router(links))
    app.include_router(event_steps_router())
    app.include_router(calendar_router(links))
    app.include_router(signups_router(services))
    app.include_router(tablet_router())
    app.include_router(unlock_router())
    app.include_router(discussion_router())
    app.include_router(discussion_ai_router(links))
    app.include_router(ai_router(links))
    app.include_router(wiki_router(links))
    app.include_router(lesson_router(links))
    app.include_router(orders_router(services))
    app.include_router(captions_router(settings.public_url))
    app.include_router(studio_router())
    app.include_router(manuscript_router(settings.church))
    app.include_router(care_router())
    app.include_router(weekly_router())
    app.include_router(cover_router())
    app.include_router(safety_router())
    app.include_router(sound_router())
    app.include_router(drive_router(settings.data_dir, links))
    app.include_router(kakao_router(links, door, settings.secure_cookies))
    app.include_router(logins_router(settings, door))
    if static_dir is not None and static_dir.exists():
        app.mount("/", StaticFiles(directory=static_dir, html=True))
    return app
