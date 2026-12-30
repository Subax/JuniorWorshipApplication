"""아이 문서와 반. 문서는 모든 선생님이 읽고, 담임과 교역자, 관리자가 고친다. 읽을 때마다 열람 기록을 남긴다."""

from typing import Annotated, Any, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints

from app import children, permissions
from app.db import Row, log_access, log_view
from app.deps import Admin, ChurchNow, Db, Me, Refused, today
from app.forms import BadValue

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class FieldBody(BaseModel):
    before: Any = None
    after: Any = None


class RestoreBody(BaseModel):
    revision: int
    seen: int
    """화면에 보이던 판본. 그 사이 바뀌었으면 복구하지 않는다."""


class ExportBody(BaseModel):
    format: Literal["json", "pdf"]


class ClassBody(BaseModel):
    name: Name


class ClassDetailBody(ClassBody):
    teacher_ids: list[int]


class ChildFieldBody(BaseModel):
    name: Name
    choices: Annotated[list[Name], Field(max_length=20)] = []
    hidden: bool = False


class NewChildFieldBody(ChildFieldBody):
    kind: Literal["text", "date", "choice"]


class StudentClassBody(BaseModel):
    class_id: int | None


def _child(student_id: int, me: Me, conn: Db) -> Row:
    child = conn.execute(
        """select s.id, s.name, %s - s.first_grade_year + 1 as grade, s.class_id, c.name as class_name, s.archived_on,
                  exists (select 1 from newcomers n where n.student_id = s.id) as newcomer,
                  array(select t.name from class_teachers h join teachers t on t.id = h.teacher_id
                        where h.class_id = s.class_id and t.active order by t.name) as teachers
           from students s left join classes c on c.id = s.class_id where s.id = %s""",
        (today().year, student_id),
    ).fetchone()
    if child is None:
        raise HTTPException(404, "학생을 찾을 수 없습니다.")
    if child["archived_on"] is not None and not permissions.edits_every_child(me):
        raise HTTPException(403, "보관한 학생의 문서는 교역자와 관리자만 열 수 있습니다.")
    return child


Child = Annotated[Row, Depends(_child)]
"""모든 선생님이 볼 수 있는 아이."""


def _editable(child: Child, me: Me, conn: Db) -> Row:
    if not permissions.edits_child(conn, me, child["id"]):
        raise HTTPException(403, "담임과 교역자, 관리자만 이 아이의 문서를 수정할 수 있습니다.")
    return child


EditableChild = Annotated[Row, Depends(_editable)]
"""이 선생님이 문서를 고칠 수 있는 아이."""


def changed(_: Any, error: Exception) -> JSONResponse:
    assert isinstance(error, children.Changed)
    return JSONResponse({"detail": str(error), "current": error.current}, 409)


def bad_value(_: Any, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 422)


def children_router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/children/{student_id}")
    def read_child(child: Child, me: Me, conn: Db, church: ChurchNow) -> dict[str, Any]:
        log_view(conn, me.id, "아이 문서 조회", [child["id"]])
        revision, document = children.current(conn, child["id"])
        custom = children.custom_fields(conn)
        return {
            "child": child,
            "document": children.for_screen(conn, document),
            "revision": revision,
            "filled": children.filled(document, custom),
            "fields": children.FIELD_COUNT + len(custom),
            "custom_fields": custom,
            "record_types": church.record_types,
            "auto": children.automatic(conn, child["id"]),
            "can_edit": permissions.edits_child(conn, me, child["id"]),
        }

    @api.put("/children/{student_id}/fields/{section}/{field}")
    def write_field(section: str, field: str, body: FieldBody, child: EditableChild, me: Me, conn: Db) -> dict[str, int]:
        try:
            revision = children.set_field(conn, child["id"], section, field, body.before, body.after, me)
        except children.NoSuchField:
            raise HTTPException(404, "양식에 없는 칸입니다. 화면을 새로 열어 주세요.") from None
        log_access(conn, me.id, f"아이 문서 수정 {section}/{field}", str(child["id"]), [child["id"]])
        return {"revision": revision}

    @api.post("/children/{student_id}/records", status_code=201)
    def add_record(body: children.NewRecord, child: EditableChild, me: Me, conn: Db, church: ChurchNow) -> dict[str, int]:
        if body.type not in church.record_types:
            raise BadValue("목록에 없는 기록 종류입니다. 화면을 새로 열어 주세요.")
        revision = children.add_record(conn, child["id"], body, me)
        log_access(conn, me.id, "아이 문서 기록 추가", str(child["id"]), [child["id"]])
        return {"revision": revision}

    @api.get("/children/{student_id}/history")
    def read_history(child: Child, me: Me, conn: Db) -> list[Row]:
        log_view(conn, me.id, "아이 문서 변경 기록 조회", [child["id"]])
        return children.history(conn, child["id"])

    @api.get("/children/{student_id}/history/{revision}")
    def read_revision(revision: int, child: Child, me: Me, conn: Db) -> dict[str, Any]:
        document = children.at(conn, child["id"], revision)
        if document is None:
            raise HTTPException(404, "변경 기록을 찾을 수 없습니다.")
        log_view(conn, me.id, "아이 문서 이전 내용 조회", [child["id"]], str(revision))
        return children.for_screen(conn, document)

    @api.post("/children/{student_id}/restore")
    def restore(body: RestoreBody, child: EditableChild, me: Me, conn: Db) -> dict[str, int]:
        revision = children.restore(conn, child["id"], body.revision, body.seen, me)
        if revision is None:
            raise HTTPException(404, "변경 기록을 찾을 수 없습니다.")
        log_access(conn, me.id, "아이 문서 복구", f"{child['id']}:{body.revision}", [child["id"]])
        return {"revision": revision}

    @api.post("/children/{student_id}/exports")
    def export(body: ExportBody, child: Child, me: Admin, conn: Db) -> dict[str, Any]:
        log_access(conn, me.id, f"아이 문서 내보내기 {body.format}", str(child["id"]), [child["id"]])
        revision, document = children.current(conn, child["id"])
        return {**children.for_export(conn, document), "id": f"C-{child['id']:04}", "revision": revision}

    @api.get("/child-fields")
    def read_fields(me: Admin, conn: Db) -> list[Row]:
        return children.custom_fields(conn, hidden=True)

    @api.post("/child-fields", status_code=201)
    def add_field(body: NewChildFieldBody, me: Admin, conn: Db) -> dict[str, int]:
        choices = _choices(body.kind, body.choices)
        try:
            row = conn.execute(
                "insert into child_fields (name, kind, choices) values (%s, %s, %s) returning id", (body.name, body.kind, choices)
            ).fetchone()
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "이미 있는 칸 이름입니다. 숨긴 칸도 확인해 주세요.") from None
        assert row is not None
        log_access(conn, me.id, "아이 문서 칸 추가", str(row["id"]))
        return {"id": row["id"]}

    @api.put("/child-fields/{field_id}")
    def change_field(field_id: int, body: ChildFieldBody, me: Admin, conn: Db) -> dict[str, bool]:
        """이름, 선택 목록, 숨김만 바꾼다. 이미 적은 값은 문서에 그대로 남는다."""
        field = conn.execute("select kind from child_fields where id = %s", (field_id,)).fetchone()
        if field is None:
            raise HTTPException(404, "칸을 찾을 수 없습니다.")
        try:
            conn.execute(
                "update child_fields set name = %s, choices = %s, hidden = %s where id = %s",
                (body.name, _choices(field["kind"], body.choices), body.hidden, field_id),
            )
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "이미 있는 칸 이름입니다. 숨긴 칸도 확인해 주세요.") from None
        log_access(conn, me.id, "아이 문서 칸 수정", str(field_id))
        return {"ok": True}

    @api.get("/classes")
    def read_classes(me: Me, conn: Db) -> list[Row]:
        return conn.execute(
            """select c.id, c.name,
                      coalesce((select jsonb_agg(jsonb_build_object('id', t.id, 'name', t.name) order by t.name)
                                from class_teachers h join teachers t on t.id = h.teacher_id
                                where h.class_id = c.id and t.active), '[]') as teachers,
                      (select count(*)::int from students s where s.class_id = c.id and s.archived_on is null) as students
               from classes c order by c.name"""
        ).fetchall()

    @api.post("/classes", status_code=201)
    def add_class(body: ClassBody, me: Admin, conn: Db) -> dict[str, int]:
        try:
            row = conn.execute("insert into classes (name) values (%s) returning id", (body.name,)).fetchone()
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "이미 있는 반 이름입니다.") from None
        assert row is not None
        log_access(conn, me.id, "반 추가", str(row["id"]))
        return {"id": row["id"]}

    @api.put("/classes/{class_id}")
    def change_class(class_id: int, body: ClassDetailBody, me: Admin, conn: Db) -> dict[str, bool]:
        try:
            found = conn.execute("update classes set name = %s where id = %s returning id", (body.name, class_id)).fetchone()
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "이미 있는 반 이름입니다.") from None
        if found is None:
            raise HTTPException(404, "반을 찾을 수 없습니다.")
        conn.execute("delete from class_teachers where class_id = %s", (class_id,))
        conn.execute(
            """insert into class_teachers (class_id, teacher_id)
               select %s, id from teachers where id = any(%s) and active and role <> 'tablet'""",
            (class_id, body.teacher_ids),
        )
        conn.execute(
            "insert into teacher_roles select teacher_id, 'homeroom' from class_teachers where class_id = %s on conflict do nothing",
            (class_id,),
        )
        log_access(conn, me.id, "반 수정", str(class_id))
        return {"ok": True}

    @api.delete("/classes/{class_id}")
    def remove_class(class_id: int, me: Admin, conn: Db) -> dict[str, bool]:
        if conn.execute("select 1 from students where class_id = %s and archived_on is null limit 1", (class_id,)).fetchone():
            raise Refused("학생이 있는 반은 삭제할 수 없습니다. 먼저 학생의 반을 옮겨 주세요.")
        conn.execute("update students set class_id = null where class_id = %s", (class_id,))
        conn.execute("delete from classes where id = %s", (class_id,))
        log_access(conn, me.id, "반 삭제", str(class_id))
        return {"ok": True}

    @api.put("/students/{student_id}/class")
    def move(student_id: int, body: StudentClassBody, me: Admin, conn: Db) -> dict[str, bool]:
        if body.class_id is not None and not conn.execute("select 1 from classes where id = %s", (body.class_id,)).fetchone():
            raise HTTPException(404, "반을 찾을 수 없습니다.")
        if not conn.execute("update students set class_id = %s where id = %s returning id", (body.class_id, student_id)).fetchone():
            raise HTTPException(404, "학생을 찾을 수 없습니다.")
        log_access(conn, me.id, "반 이동", f"{student_id}:{body.class_id}", [student_id])
        return {"ok": True}

    return api


def _choices(kind: str, choices: list[str]) -> list[str]:
    if kind != "choice":
        return []
    if not choices:
        raise HTTPException(422, "선택할 내용을 한 개 이상 입력해 주세요.")
    return list(dict.fromkeys(choices))
