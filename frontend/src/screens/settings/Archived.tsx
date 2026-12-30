import { useState } from "react";
import { post } from "../../api";
import { Private, PrivateInput } from "../../privacy";
import { Actions, Button, Dialog, Field, Loaded, Problem, Section, plainDate, useAction, useAttempt, useLoad, useToast } from "../../ui";

interface Archived {
  id: number;
  name: string;
  grade: number;
  archived_on: string;
  class_name: string | null;
}

export function ArchivedStudents() {
  const [load, reload] = useLoad<Archived[]>("/students/archived");
  const [erasing, setErasing] = useState<Archived | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  return (
    <div className="w-full max-w-184">
      <Section title="보관한 학생" icon="archive">
        <p className="mb-3 text-soft">명단과 태블릿에는 나오지 않고 기록은 남아 있습니다. 명단 복귀를 누르면 다시 나옵니다.</p>
        <Loaded load={load} retry={reload}>
          {(students) =>
            students.length === 0 ? (
              <p className="border-t border-line py-5 text-soft">보관한 학생이 없습니다.</p>
            ) : (
              <ul className="divide-y divide-line border-y border-line">
                {students.map((student) => (
                  <li key={student.id} className="flex flex-wrap items-center gap-2 py-2.5">
                    <span className="min-w-48 flex-1 leading-snug">
                      <b className="font-semibold">
                        <Private>{student.name}</Private>
                      </b>
                      <span className="block text-soft">
                        {student.class_name ?? "반 미정"}, {plainDate(student.archived_on)} 보관
                      </span>
                    </span>
                    <Button
                      tone="plain"
                      icon="undo-2"
                      disabled={busy}
                      onClick={() =>
                        run(async () => {
                          await post("/students/unarchive", { student_ids: [student.id] });
                          await reload();
                          toast({
                            text: "명단으로 돌아왔습니다.",
                            undo: () =>
                              void run(async () => {
                                await post("/students/archive", { student_ids: [student.id] });
                                await reload();
                              }),
                          });
                        })
                      }
                    >
                      명단 복귀
                    </Button>
                    <Button tone="text" className="text-danger" onClick={() => setErasing(student)}>
                      영구 삭제
                    </Button>
                  </li>
                ))}
              </ul>
            )
          }
        </Loaded>
      </Section>
      {erasing && (
        <Dialog title="학생 영구 삭제" onClose={() => setErasing(null)}>
          <Erase
            student={erasing}
            onClose={() => setErasing(null)}
            onErased={async () => {
              await reload();
              setErasing(null);
              toast({ text: "모든 기록을 삭제했습니다." });
            }}
          />
        </Dialog>
      )}
    </div>
  );
}

/** 되돌릴 수 없는 일이라 이름과 비밀번호를 모두 확인한다. */
function Erase({ student, onErased, onClose }: { student: Archived; onErased: () => Promise<void>; onClose: () => void }) {
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await post(`/students/${student.id}/erase`, { name, password });
        await onErased();
      })}
    >
      <p>
        <b className="font-semibold">
          <Private>{student.name}</Private>
        </b>{" "}
        학생의 출석, 달란트, 사진 이름, 문서를 모두 삭제합니다. 되돌릴 수 없습니다. 백업 파일에는 최대 14일 동안 남습니다.
      </p>
      <label className="block">
        <span className="font-semibold">학생 이름을 그대로 입력해 주세요</span>
        <PrivateInput className="field mt-1" required value={name} onChange={(event) => setName(event.target.value)} />
      </label>
      <Field label="내 비밀번호" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" tone="danger" disabled={busy}>
          영구 삭제
        </Button>
      </Actions>
    </form>
  );
}
