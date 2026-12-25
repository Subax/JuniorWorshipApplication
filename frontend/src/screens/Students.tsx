import { useState } from "react";
import { type Church, type Me, type Student, call, post } from "../api";
import { PicturePad } from "../pictures";
import { Button, Choices, Field, Loaded, Notice, Section, todayInKorea, useAction, useLoad, useToast } from "../ui";

export function StudentsScreen({ church, me }: { church: Church; me: Me }) {
  const [load, reload] = useLoad<Student[]>("/students");
  const [open, setOpen] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [text, setText] = useState("");
  const [onlyFaceless, setOnlyFaceless] = useState(false);
  const shownOf = (students: Student[]) =>
    students.filter((s) => s.id === open || (s.name.includes(text.trim()) && (!onlyFaceless || needsFace(s))));
  return (
    <div className="mx-auto max-w-2xl">
      {adding ? (
        <Section title="학생 등록">
          <AddStudent
            grades={church.grades}
            onAdded={(id) => {
              reload();
              setAdding(false);
              setText("");
              setOnlyFaceless(false);
              setOpen(id);
            }}
            onClose={() => setAdding(false)}
          />
        </Section>
      ) : (
        <Button className="w-full" onClick={() => setAdding(true)}>
          학생 등록하기
        </Button>
      )}
      <Section title="학생 명단">
        <Loaded load={load} retry={reload}>
          {(students) =>
            students.length === 0 ? (
              <Notice emoji="🙂" title="아직 등록된 학생이 없습니다." />
            ) : (
              <>
                <div className="mb-4 flex items-end gap-2">
                  <div className="flex-1">
                    <Field label="이름 찾기" type="search" autoComplete="off" value={text} onChange={(e) => setText(e.target.value)} />
                  </div>
                  <button
                    type="button"
                    aria-pressed={onlyFaceless}
                    className="press min-h-12 rounded-xl border border-line bg-white px-4 font-semibold aria-pressed:border-main aria-pressed:bg-main"
                    onClick={() => setOnlyFaceless(!onlyFaceless)}
                  >
                    얼굴 등록 필요 {students.filter(needsFace).length}
                  </button>
                </div>
                <ul className="divide-y divide-line rounded-3xl bg-white px-5">
                  {shownOf(students).map((student) => (
                    <li key={student.id} ref={student.id === open ? showNew : undefined}>
                      <button
                        type="button"
                        aria-expanded={open === student.id}
                        className="flex min-h-14 w-full items-center justify-between text-left"
                        onClick={() => setOpen(open === student.id ? null : student.id)}
                      >
                        <span>
                          <b>{student.name}</b> <span className="text-soft">{student.grade}학년</span>
                        </span>
                        <span className="text-sm font-semibold text-soft">{statusOf(student)}</span>
                      </button>
                      {open === student.id && <StudentPanel student={student} me={me} onChanged={reload} />}
                    </li>
                  ))}
                </ul>
              </>
            )
          }
        </Loaded>
      </Section>
    </div>
  );
}

const needsFace = (student: Student) => student.faces === 0 && !!(student.photo_consent || student.face_consent);

/** 펼친 학생이 화면 밖에 있으면 보이는 곳으로 옮긴다. */
const showNew = (row: HTMLLIElement | null) => row?.scrollIntoView({ block: "nearest" });

function statusOf(student: Student): string {
  if (!student.photo_consent && !student.face_consent) return "얼굴 동의 없음";
  return student.faces > 0 ? "😊 얼굴 등록 완료" : "얼굴 등록 필요";
}

function AddStudent({ grades, onAdded, onClose }: { grades: number[]; onAdded: (id: number) => void; onClose: () => void }) {
  const [name, setName] = useState("");
  const [grade, setGrade] = useState(grades[0]!);
  const [signedOn, setSignedOn] = useState("");
  const [newcomer, setNewcomer] = useState(false);
  const { busy, run } = useAction();
  return (
    <form
      className="space-y-4 rounded-3xl bg-white p-5"
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          const { id } = await post<{ id: number }>("/students", { name, grade, consent_signed_on: signedOn, newcomer });
          onAdded(id);
        });
      }}
    >
      <Field label="이름" required maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
      <Choices
        label="학년"
        options={grades.map((value) => ({ value, label: `${value}` }))}
        value={grade}
        onChange={setGrade}
      />
      <Field
        label="등록 동의서 서명 날짜"
        hint="보호자가 서명한 종이 동의서를 받은 뒤 등록합니다."
        type="date"
        required
        max={todayInKorea()}
        value={signedOn}
        onChange={(e) => setSignedOn(e.target.value)}
      />
      <label className="flex min-h-12 items-center gap-3 font-semibold">
        <input
          type="checkbox"
          className="size-6 accent-button"
          checked={newcomer}
          onChange={(e) => setNewcomer(e.target.checked)}
        />
        🌱 새 친구예요 (환영 과정 시작)
      </label>
      <div className="flex gap-3">
        <Button type="submit" disabled={busy}>
          등록하기
        </Button>
        <Button tone="plain" onClick={onClose}>
          닫기
        </Button>
      </div>
    </form>
  );
}

const CONSENTS = [
  {
    kind: "photo",
    label: "활동 사진 분류와 보호자 공유",
    signedOn: (s: Student) => s.photo_consent,
    lost: "사진 분류 기록과 보호자 앨범",
  },
  { kind: "face", label: "태블릿 얼굴 인증", signedOn: (s: Student) => s.face_consent, lost: "얼굴 인증 등록" },
];

function StudentPanel({ student, me, onChanged }: { student: Student; me: Me; onChanged: () => void }) {
  const toast = useToast();
  const { busy, run } = useAction();

  const register = (file: File) =>
    run(async () => {
      const body = new FormData();
      body.append("photo", file);
      await post(`/students/${student.id}/face`, body);
      onChanged();
      toast({ text: `${student.name} 얼굴을 등록했습니다.` });
    });

  return (
    <div className="space-y-4 pb-5">
      <ul className="space-y-2">
        {CONSENTS.map((consent) => (
          <ConsentRow key={consent.kind} student={student} me={me} consent={consent} onChanged={onChanged} />
        ))}
      </ul>
      {(student.photo_consent || student.face_consent) && (
        <>
          <p className="text-sm text-soft">얼굴 사진은 저장하지 않고, 얼굴 특징만 암호화해서 보관합니다.</p>
          <div className="flex flex-wrap gap-3">
            <label className="inline-flex min-h-12 cursor-pointer items-center rounded-xl bg-button px-5 font-semibold text-white has-focus-visible:outline-3">
              {busy ? "⏳ 얼굴을 확인하는 중" : student.faces > 0 ? "📸 얼굴 사진 추가" : "📸 얼굴 등록하기"}
              <input
                type="file"
                accept="image/*"
                className="sr-only"
                disabled={busy}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (file) void register(file);
                }}
              />
            </label>
            {student.faces > 0 && student.photo_consent && (
              <>
                <a
                  href={`#/photos/person/${student.id}`}
                  className="inline-flex min-h-12 items-center rounded-xl border border-line px-5 font-semibold"
                >
                  사진 보기
                </a>
                <Button
                  tone="plain"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await post("/faces/rescan");
                      toast({ text: "지난 사진에서 얼굴을 찾기 시작합니다." });
                    })
                  }
                >
                  지난 사진에서 찾기
                </Button>
              </>
            )}
          </div>
        </>
      )}
      <PictureRow student={student} onChanged={onChanged} />
    </div>
  );
}

function PictureRow({ student, onChanged }: { student: Student; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const toast = useToast();
  const { busy, run } = useAction();
  const path = `/students/${student.id}/pictures`;
  const save = (method: string, body: unknown, text: string) =>
    run(async () => {
      await call(method, path, body);
      setOpen(false);
      onChanged();
      toast({ text });
    });
  return (
    <div className="rounded-2xl bg-paper p-4">
      <div className="flex items-center justify-between gap-3">
        <span>
          <b>그림 비밀번호</b>
          <span className="block text-sm text-soft">
            {student.pictures ? "✅ 등록 완료" : "등록하면 태블릿에서 이름을 누른 뒤 그림을 확인합니다."}
          </span>
        </span>
        <Button tone="plain" className="shrink-0" onClick={() => setOpen(!open)}>
          {open ? "닫기" : student.pictures ? "다시 정하기" : "정하기"}
        </Button>
      </div>
      {open && (
        <div className="mt-4 space-y-4">
          <p className="text-center font-semibold">학생이 직접 그림 3개를 순서대로 누릅니다.</p>
          <PicturePad
            disabled={busy}
            onPicked={(pictures) => save("PUT", { pictures }, `${student.name}의 그림 비밀번호를 저장했습니다.`)}
          />
          {student.pictures && (
            <Button
              tone="plain"
              disabled={busy}
              onClick={() => save("DELETE", undefined, `${student.name}의 그림 비밀번호를 삭제했습니다.`)}
            >
              비밀번호 없애기
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

function ConsentRow({
  student,
  me,
  consent,
  onChanged,
}: {
  student: Student;
  me: Me;
  consent: (typeof CONSENTS)[number];
  onChanged: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(todayInKorea);
  const { busy, run } = useAction();
  const signedOn = consent.signedOn(student);
  const path = `/students/${student.id}/consents/${consent.kind}`;
  const save = (method: string, body?: unknown) =>
    run(async () => {
      await call(method, path, body);
      setOpen(false);
      onChanged();
    });

  return (
    <li className="rounded-2xl bg-paper p-4">
      <div className="flex items-center justify-between gap-3">
        <span>
          <b>{consent.label}</b>
          <span className="block text-sm text-soft">{signedOn ? `✅ ${signedOn} 동의` : "동의서 없음"}</span>
        </span>
        {(!signedOn || me.role === "admin") && (
          <Button tone="plain" className="shrink-0" onClick={() => setOpen(!open)}>
            {signedOn ? "철회" : "동의 기록"}
          </Button>
        )}
      </div>
      {open && !signedOn && (
        <form
          className="mt-3 space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            void save("PUT", { signed_on: date });
          }}
        >
          <Field
            label="서명 날짜"
            hint="보호자가 서명한 종이 동의서를 받은 뒤 입력합니다."
            type="date"
            required
            max={todayInKorea()}
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
          <Button type="submit" disabled={busy}>
            저장하기
          </Button>
        </form>
      )}
      {open && signedOn && (
        <div role="alert" className="mt-3 rounded-2xl bg-warn p-4">
          <p className="font-semibold">
            {student.name}의 {consent.lost}을 삭제합니다. 삭제 후에는 되돌릴 수 없습니다.
          </p>
          <div className="mt-3 flex gap-3">
            <Button tone="plain" onClick={() => setOpen(false)}>
              취소
            </Button>
            <Button tone="danger" disabled={busy} onClick={() => save("DELETE")}>
              삭제하기
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}
