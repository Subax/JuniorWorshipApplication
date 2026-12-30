"""학생 명단 관리. 모두 관리자만 사용한다."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app import merge, roster_file, students
from app.config import Church, Short
from app.db import Row, log_access, log_view
from app.deps import Admin, ChurchNow, Db, confirm_password, today
from app.forms import BadValue, Refused
from app.links import Links, ai_desk
from app.roster_table import Table

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
StudentIds = Annotated[list[int], Field(min_length=1, max_length=1000)]


class StudentChangeBody(BaseModel):
    name: Short
    grade: int


class StudentsBody(BaseModel):
    student_ids: StudentIds


class MoveBody(StudentsBody):
    class_id: int | None


class RosterRow(BaseModel):
    line: int = 0
    name: str
    grade: int | None
    class_name: str = ""
    consent_signed_on: date | None
    where: Annotated[str, Field(max_length=80)] = ""
    """파일에서의 자리."""
    details: Annotated[dict[Annotated[str, Field(max_length=60)], Annotated[str, Field(max_length=2000)]], Field(max_length=60)] = {}
    """아이 문서에 넣을 값. 이름은 roster_table의 Column.means와 같다."""
    unsure: list[str] = []
    hints: list[str] = []


class RosterBody(BaseModel):
    rows: Annotated[list[RosterRow], Field(min_length=1, max_length=roster_file.MAX_ROWS)]


class Placement(BaseModel):
    student_id: int
    class_id: int | None


class PromotionBody(BaseModel):
    placements: list[Placement]
    archive: list[int]
    """졸업해서 보관할 학생."""


class MergeBody(BaseModel):
    keep_id: int
    remove_id: int


class EraseBody(BaseModel):
    name: str
    password: str = Field(max_length=200)


def check_grade(church: Church, grade: int) -> None:
    if grade not in church.grades:
        raise HTTPException(422, f"학년은 {church.grades[0]}에서 {church.grades[-1]} 사이여야 합니다.")


def students_router(links: Links) -> APIRouter:
    api = APIRouter(prefix="/api/students")

    @api.get("/archived")
    def read_archived(me: Admin, conn: Db) -> list[Row]:
        found = students.archived(conn)
        log_view(conn, me.id, "보관한 학생 조회", [student["id"] for student in found])
        return found

    @api.post("/move")
    def move(body: MoveBody, me: Admin, conn: Db) -> dict[str, bool]:
        students.move(conn, body.student_ids, body.class_id)
        for student_id in body.student_ids:
            log_access(conn, me.id, "반 이동", f"{student_id}:{body.class_id}", [student_id])
        return {"ok": True}

    @api.post("/archive")
    def archive(body: StudentsBody, me: Admin, conn: Db) -> dict[str, bool]:
        students.archive(conn, body.student_ids)
        for student_id in body.student_ids:
            log_access(conn, me.id, "학생 보관", str(student_id), [student_id])
        return {"ok": True}

    @api.post("/unarchive")
    def unarchive(body: StudentsBody, me: Admin, conn: Db) -> dict[str, bool]:
        students.unarchive(conn, body.student_ids)
        for student_id in body.student_ids:
            log_access(conn, me.id, "학생 보관 해제", str(student_id), [student_id])
        return {"ok": True}

    @api.get("/promotion")
    def read_promotion(me: Admin, conn: Db, church: ChurchNow, year: int | None = None) -> dict[str, Any]:
        year = year or today().year
        if year not in (today().year, today().year + 1):
            raise HTTPException(422, "올해나 내년만 선택이 가능합니다.")
        found = students.promotion(conn, year, church.grades[-1])
        log_view(conn, me.id, "진급 명단 조회", [student["id"] for student in (*found["students"], *found["graduates"])], str(year))
        return found

    @api.post("/promotion")
    def promote(body: PromotionBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, bool]:
        """반을 새로 정하고 졸업한 학생을 보관한다. 한 명이라도 문제가 있으면 아무것도 바꾸지 않는다."""
        year = today().year + (1 if today().month == 12 else 0)
        graduates = {row["id"] for row in students.promotion(conn, year, church.grades[-1])["graduates"]}
        if set(body.archive) - graduates:
            raise Refused("졸업 대상이 아닌 학생이 있습니다. 화면을 새로 열어 주세요.")
        rooms: dict[int | None, list[int]] = {}
        for placement in body.placements:
            rooms.setdefault(placement.class_id, []).append(placement.student_id)
        for class_id, student_ids in rooms.items():
            students.move(conn, student_ids, class_id)
        if body.archive:
            students.archive(conn, body.archive)
        log_access(conn, me.id, "새 학년 진급", f"반 배정 {len(body.placements)}명, 보관 {len(body.archive)}명")
        return {"ok": True}

    @api.get("/form.xlsx")
    def read_form(me: Admin) -> Response:
        headers = {"Content-Disposition": "attachment; filename*=UTF-8''%ED%95%99%EC%83%9D%20%EB%AA%85%EB%8B%A8.xlsx"}
        return Response(roster_file.form(), media_type=XLSX, headers=headers)

    @api.post("/import/preview")
    def preview_import(
        file: UploadFile, me: Admin, conn: Db, church: ChurchNow, tables: Annotated[str | None, Form(max_length=200_000)] = None
    ) -> dict[str, Any]:
        """파일을 읽어 문제를 알려 준다. 아무것도 저장하지 않는다. tables는 화면에서 고친 표이며, 있으면 AI를 쓰지 않는다."""
        data = file.file.read(roster_file.MAX_BYTES + 1)
        if len(data) > roster_file.MAX_BYTES:
            raise HTTPException(413, "2MB 이하의 엑셀 파일이 필요합니다.")
        try:
            chosen = None if tables is None else TypeAdapter(list[Table]).validate_json(tables)
        except ValidationError:
            raise BadValue("칸의 선택을 읽지 못했습니다. 파일을 다시 선택해 주세요.") from None
        return roster_file.preview(conn, ai_desk(links, conn, church, me.id), church, file.filename or "", data, chosen)

    @api.post("/import/check")
    def check_import(body: RosterBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, Any]:
        """화면에서 고친 줄을 다시 확인한다. 아무것도 저장하지 않는다."""
        return roster_file.answer(conn, church, [row.model_dump() for row in body.rows])

    @api.post("/import", status_code=201)
    def import_rows(body: RosterBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, int]:
        """미리보기에서 확인한 줄을 등록한다. 문제가 있는 줄이 하나라도 있으면 모두 등록하지 않는다."""
        rows = roster_file.check(conn, church, [row.model_dump() for row in body.rows])
        if wrong := next((row for row in rows if row["problems"]), None):
            raise BadValue(f"{wrong['where'] or f'{wrong["line"]}번째 줄'}: {wrong['problems'][0]}")
        added = roster_file.add(conn, rows, me)
        for student_id in added:
            log_access(conn, me.id, "학생 등록", str(student_id), [student_id])
        return {"added": len(added)}

    @api.get("/merge")
    def preview_merge(keep_id: int, remove_id: int, me: Admin, conn: Db) -> dict[str, Any]:
        log_view(conn, me.id, "중복 학생 비교", [keep_id, remove_id])
        return merge.preview(conn, keep_id, remove_id)

    @api.post("/merge")
    def merge_students(body: MergeBody, me: Admin, conn: Db) -> dict[str, bool]:
        merge.merge(conn, body.keep_id, body.remove_id, me)
        log_access(conn, me.id, "중복 학생 병합", f"{body.keep_id}:{body.remove_id}", [body.keep_id, body.remove_id])
        return {"ok": True}

    @api.put("/{student_id}")
    def change_student(student_id: int, body: StudentChangeBody, me: Admin, conn: Db, church: ChurchNow) -> dict[str, bool]:
        check_grade(church, body.grade)
        changed = conn.execute(
            "update students set name = %s, first_grade_year = %s where id = %s and archived_on is null",
            (body.name, today().year - body.grade + 1, student_id),
        )
        if changed.rowcount == 0:
            raise HTTPException(404, "학생을 찾을 수 없습니다.")
        log_access(conn, me.id, "학생 정보 수정", str(student_id), [student_id])
        return {"ok": True}

    @api.post("/{student_id}/erase")
    def erase(student_id: int, body: EraseBody, me: Admin, conn: Db) -> dict[str, bool]:
        """영구 삭제. 학생의 이름과 관리자의 비밀번호를 모두 확인한다."""
        student = conn.execute("select name from students where id = %s for update", (student_id,)).fetchone()
        if student is None:
            raise HTTPException(404, "학생을 찾을 수 없습니다.")
        if body.name.strip() != student["name"]:
            raise HTTPException(422, "입력한 이름이 학생의 이름과 다릅니다.")
        confirm_password(conn, me, body.password)
        students.erase(conn, student_id)
        log_access(conn, me.id, "학생 영구 삭제", str(student_id), [student_id])
        return {"ok": True}

    return api
