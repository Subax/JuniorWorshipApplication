import { useState } from "react";
import { type ClassRoom, post } from "../../api";
import { Private, useNameFor } from "../../privacy";
import { Bar, Button, Loaded, Notice, Problem, Section, messageOf, todayInKorea, useAttempt, useLoad, useToast } from "../../ui";
import { ClassSelect } from "./Roster";

interface Riser {
  id: number;
  name: string;
  grade: number;
  class_id: number | null;
  class_name: string | null;
}
interface Plan {
  year: number;
  students: Riser[];
  graduates: Riser[];
}

/** 12월에는 내년 명단을, 그 밖의 달에는 올해 명단을 정한다. 서버가 졸업을 정하는 기준과 같다. */
function yearToPlan(): number {
  const [year, month] = todayInKorea().split("-").map(Number) as [number, number];
  return month === 12 ? year + 1 : year;
}

export function Promotion() {
  const [plan, reload] = useLoad<Plan>(`/students/promotion?year=${yearToPlan()}`);
  const [rooms, reloadRooms] = useLoad<ClassRoom[]>("/classes");
  return (
    <Loaded load={plan} retry={reload}>
      {(found) => (
        <Loaded load={rooms} retry={reloadRooms}>
          {(classes) =>
            found.students.length + found.graduates.length === 0 ? (
              <Notice icon="graduation-cap" title="등록한 학생이 없습니다." />
            ) : (
              <Arrange plan={found} classes={classes} reload={reload} />
            )
          }
        </Loaded>
      )}
    </Loaded>
  );
}

const valueOf = (id: number | null) => (id === null ? "none" : `${id}`);

function Arrange({ plan, classes, reload }: { plan: Plan; classes: ClassRoom[]; reload: () => Promise<void> }) {
  /** 새로 정한 반만 담는다. */
  const [rooms, setRooms] = useState<Record<number, number | null>>({});
  const [leaving, setLeaving] = useState(true);
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const nameFor = useNameFor();
  const grades = [...new Set(plan.students.map((student) => student.grade))].sort((a, b) => a - b);
  const roomOf = (student: Riser) => (student.id in rooms ? rooms[student.id]! : student.class_id);
  const moved = plan.students.filter((student) => roomOf(student) !== student.class_id);
  const archived = leaving ? plan.graduates.map((student) => student.id) : [];

  const send = async (placements: { student_id: number; class_id: number | null }[], archive: number[]) => {
    await post("/students/promotion", { placements, archive });
    setRooms({});
    await reload();
  };
  const save = () =>
    attempt(async () => {
      const before = moved.map((student) => ({ student_id: student.id, class_id: student.class_id }));
      await send(moved.map((student) => ({ student_id: student.id, class_id: roomOf(student) })), archived);
      toast({
        text: `반 이동 ${moved.length}명, 졸업 보관 ${archived.length}명을 마쳤습니다.`,
        undo: () =>
          void (async () => {
            if (archived.length > 0) await post("/students/unarchive", { student_ids: archived });
            await send(before, []);
          })().catch((error: unknown) => toast({ text: messageOf(error) })),
      });
    });

  return (
    <>
      <div className="w-full max-w-184">
        <p>
          학년은 해가 바뀌면 저절로 올라갑니다. {plan.year}년의 반만 정해 주세요. 적용한 순간부터 반이 바뀌므로 새 학년을 시작하는 주에 적용하는 것이 좋습니다.
        </p>
        {plan.graduates.length > 0 && (
          <Section title={`졸업 ${plan.graduates.length}명`} icon="graduation-cap">
            <label className="flex min-h-11 items-center gap-3 font-medium">
              <input type="checkbox" className="size-6 accent-button" checked={leaving} onChange={(event) => setLeaving(event.target.checked)} />
              졸업한 학생을 보관합니다. 기록은 남고 명단에서 빠집니다.
            </label>
            <p className="mt-1 text-soft">
              <Private wide>{plan.graduates.map((student) => student.name).join(", ")}</Private>
            </p>
          </Section>
        )}
        {grades.map((grade) => {
          const group = plan.students.filter((student) => student.grade === grade);
          return (
            <Section
              key={grade}
              title={`${plan.year}년 ${grade}학년, ${group.length}명`}
              action={
                <span className="flex items-center gap-2">
                  <span className="text-soft phone:hidden">모두 같은 반으로</span>
                  <ClassSelect
                    label={`${grade}학년 전체 반`}
                    classes={classes}
                    empty="반 선택"
                    className="w-36"
                    value=""
                    onPick={(classId) => setRooms({ ...rooms, ...Object.fromEntries(group.map((student) => [student.id, classId])) })}
                  />
                </span>
              }
            >
              <ul className="divide-y divide-line border-y border-line">
                {group.map((student) => (
                  <li key={student.id} className={`flex items-center gap-3 py-1.5 ${moved.includes(student) ? "bg-leaf" : ""}`}>
                    <span className="flex-1 pl-2 leading-snug">
                      <b className="block font-semibold">
                        <Private>{student.name}</Private>
                      </b>
                      <span className="text-soft">지금 {student.class_name ?? "반 미정"}</span>
                    </span>
                    <ClassSelect
                      label={`${nameFor(student.name)} 새 반`}
                      classes={classes}
                      className="w-44 border-line phone:w-36"
                      value={valueOf(roomOf(student))}
                      onPick={(classId) => setRooms({ ...rooms, [student.id]: classId })}
                    />
                  </li>
                ))}
              </ul>
            </Section>
          );
        })}
      </div>
      <Bar
        title={`반 이동 ${moved.length}명, 졸업 보관 ${archived.length}명`}
        note={<Problem>{problem}</Problem>}
      >
        <Button icon="check" disabled={busy || moved.length + archived.length === 0} onClick={() => void save()}>
          진급 적용
        </Button>
      </Bar>
    </>
  );
}
