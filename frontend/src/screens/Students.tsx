import { useState } from "react";
import { type Church, type Me, type Student, call, post } from "../api";
import { Button, Field, Loaded, Notice, Section, useAction, useLoad, useToast } from "../ui";

export function StudentsScreen({ church, me }: { church: Church; me: Me }) {
  const [load, reload] = useLoad<Student[]>("/students");
  const [open, setOpen] = useState<number | null>(null);
  return (
    <div className="mx-auto max-w-2xl">
      <Section title="학생 등록">
        <AddStudent grades={church.grades} onAdded={(id) => (reload(), setOpen(id))} />
      </Section>
      <Section title="학생 명단">
        <Loaded load={load} retry={reload}>
          {(students) =>
            students.length === 0 ? (
              <Notice emoji="🙂" title="아직 등록된 학생이 없습니다." />
            ) : (
              <ul className="divide-y divide-line rounded-3xl bg-white px-5">
                {students.map((student) => (
                  <li key={student.id}>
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
            )
          }
        </Loaded>
      </Section>
    </div>
  );
}

function statusOf(student: Student): string {
  if (!student.photo_consent) return "동의서 필요";
  return student.faces > 0 ? "😊 얼굴 등록 완료" : "얼굴 등록 필요";
}

function AddStudent({ grades, onAdded }: { grades: number[]; onAdded: (id: number) => void }) {
  const [name, setName] = useState("");
  const [grade, setGrade] = useState(grades[0]!);
  const { busy, run } = useAction();
  return (
    <form
      className="space-y-4 rounded-3xl bg-white p-5"
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          const { id } = await post<{ id: number }>("/students", { name, grade });
          setName("");
          onAdded(id);
        });
      }}
    >
      <Field label="이름" required maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
      <fieldset>
        <legend className="font-semibold">학년</legend>
        <div className="mt-1 grid grid-cols-6 gap-2">
          {grades.map((value) => (
            <label
              key={value}
              className="flex min-h-12 items-center justify-center rounded-xl border border-line font-semibold has-checked:border-main has-checked:bg-main has-focus-visible:outline-3"
            >
              <input
                type="radio"
                name="grade"
                className="sr-only"
                checked={grade === value}
                onChange={() => setGrade(value)}
              />
              {value}
            </label>
          ))}
        </div>
      </fieldset>
      <Button type="submit" disabled={busy}>
        등록하기
      </Button>
    </form>
  );
}

function StudentPanel({ student, me, onChanged }: { student: Student; me: Me; onChanged: () => void }) {
  const [signedOn, setSignedOn] = useState("");
  const toast = useToast();
  const { busy, run } = useAction();
  const [confirming, setConfirming] = useState(false);

  if (!student.photo_consent)
    return (
      <form
        className="space-y-3 pb-5"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            await call("PUT", `/students/${student.id}/photo-consent`, { signed_on: signedOn });
            onChanged();
          });
        }}
      >
        <Field
          label="사진 분류 동의서 서명 날짜"
          hint="보호자가 서명한 종이 동의서를 받은 뒤 입력합니다."
          type="date"
          required
          value={signedOn}
          onChange={(e) => setSignedOn(e.target.value)}
        />
        <Button type="submit" disabled={busy}>
          동의 기록하기
        </Button>
      </form>
    );

  const register = (file: File) =>
    run(async () => {
      const body = new FormData();
      body.append("photo", file);
      await post(`/students/${student.id}/face`, body);
      onChanged();
      toast({ text: `${student.name} 얼굴을 등록했습니다.` });
    });

  return (
    <div className="space-y-3 pb-5">
      <p className="text-sm text-soft">
        동의 날짜 {student.photo_consent}. 얼굴 사진은 저장하지 않고, 얼굴 특징만 암호화해서 보관합니다.
      </p>
      <div className="flex flex-wrap gap-3">
        <label className="inline-flex min-h-12 cursor-pointer items-center rounded-xl bg-button px-5 font-semibold text-white has-focus-visible:outline-3">
          📸 {student.faces > 0 ? "얼굴 사진 추가" : "얼굴 등록하기"}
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
        {student.faces > 0 && (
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
        {me.role === "admin" && !confirming && (
          <Button tone="danger" onClick={() => setConfirming(true)}>
            동의 철회
          </Button>
        )}
      </div>
      {confirming && (
        <div role="alert" className="rounded-2xl bg-warn p-4">
          <p className="font-semibold">
            {student.name}의 얼굴 정보와 사진 분류 기록을 삭제합니다. 삭제 후에는 되돌릴 수 없습니다.
          </p>
          <div className="mt-3 flex gap-3">
            <Button tone="plain" onClick={() => setConfirming(false)}>
              취소
            </Button>
            <Button
              tone="danger"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await call("DELETE", `/students/${student.id}/photo-consent`);
                  onChanged();
                })
              }
            >
              삭제하기
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
