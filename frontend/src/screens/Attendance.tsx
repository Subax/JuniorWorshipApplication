import { type ReactNode, useRef, useState } from "react";
import { type Attendee, call, get } from "../api";
import { Avatar } from "../Stage";
import { matches } from "../hangul";
import { Icon } from "../icons";
import { Private, PrivateInput, useHidden, useNameFor } from "../privacy";
import { Loaded, Notice, koreanDate, messageOf, todayInKorea, useLoad, useToast } from "../ui";
import { letterOf } from "./child/student";

const STATES = [
  { state: "on_time", label: "정시" },
  { state: "late", label: "지각" },
  { state: null, label: "결석" },
] as const;

const ATTITUDES = [
  { score: 3, label: "아주 좋음" },
  { score: 2, label: "좋음" },
  { score: 1, label: "노력 중" },
];

type Mark = Pick<Attendee, "state" | "attitude">;

export function AttendanceScreen() {
  const [day, setDay] = useState(todayInKorea);
  return (
    <div className="mx-auto w-full max-w-180">
      <Sheet key={day} day={day}>
        <input
          type="date"
          aria-label="날짜"
          className="field w-auto"
          max={todayInKorea()}
          value={day}
          onChange={(e) => e.target.value && setDay(e.target.value)}
        />
      </Sheet>
    </div>
  );
}

function Sheet({ day, children }: { day: string; children: ReactNode }) {
  const [load, reload] = useLoad<Attendee[]>(`/attendance?held_on=${day}`);
  /** 서버의 답을 기다리지 않고 먼저 보여 주는 변경. 실패하면 지운다. */
  const [marks, setMarks] = useState<Record<number, Mark>>({});
  const [text, setText] = useState("");
  const [onlyMissing, setOnlyMissing] = useState(false);
  const toast = useToast();
  const hidden = useHidden();
  const nameFor = useNameFor();
  /** 빠르게 두 번 고쳐도 누른 순서대로 저장한다. */
  const queue = useRef(Promise.resolve());

  const save = (student: Attendee, mark: Mark, path: string, change: object) => {
    setMarks((now) => ({ ...now, [student.id]: mark }));
    queue.current = queue.current.then(async () => {
      try {
        await call("PUT", `/attendance/${student.id}${path}`, { held_on: day, ...change });
      } catch (error) {
        toast({
          text: (
            <>
              <Private>{student.name}</Private>: {messageOf(error)}
            </>
          ),
        });
        // 앞서 저장된 변경까지 서버 기준으로 다시 읽는다.
        const fresh = await get<Attendee[]>(`/attendance?held_on=${day}`).catch(() => null);
        const row = (fresh ?? (load.state === "ready" ? load.data : [])).find((other) => other.id === student.id);
        if (row) setMarks((now) => ({ ...now, [student.id]: { state: row.state, attitude: row.attitude } }));
      }
    });
  };

  return (
    <Loaded load={load} retry={reload}>
      {(saved) => {
        if (saved.length === 0) return <Notice icon="smile" title="아직 등록된 학생이 없습니다." />;
        const students = saved.map((student) => ({ ...student, ...marks[student.id] }));
        const arrived = students.filter((student) => student.state).length;
        const shown = students.filter((student) => matches(student.name, text) && !(onlyMissing && student.state));
        return (
          <>
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="text-[1.75rem] leading-tight font-bold tracking-tight">
                  {students.length}명 중 {arrived}명 출석
                </h2>
                <p className="mt-1 text-soft">{koreanDate(day)}. 누르면 바로 저장됩니다.</p>
              </div>
              {children}
            </div>
            <div className="mt-4 mb-3 flex gap-2">
              <PrivateInput type="search" aria-label="아이 찾기" placeholder="이름이나 초성" value={text} onChange={(e) => setText(e.target.value)} />
              <button
                type="button"
                aria-pressed={onlyMissing}
                className="press min-h-11.5 shrink-0 rounded-full px-4 font-medium inset-ring inset-ring-rim aria-pressed:bg-leaf-deep aria-pressed:font-semibold aria-pressed:inset-ring-0"
                onClick={() => setOnlyMissing(!onlyMissing)}
              >
                미출석 {students.length - arrived}
              </button>
            </div>
            {shown.length === 0 ? (
              <p className="border-t border-line py-8 text-center text-soft">
                {text.trim() ? "찾는 이름이 없습니다." : "모두 출석했습니다."}
              </p>
            ) : (
              <ul className="divide-y divide-line border-t border-line">
                {shown.map((student) => (
                  <li key={student.id} className="flex flex-wrap items-center gap-3 py-2.5">
                    <Avatar id={student.id} letter={hidden ? "" : letterOf(student.name)} />
                    <span className="mr-auto leading-snug">
                      <span className="block font-semibold">
                        <Private>{student.name}</Private>
                      </span>
                      <span className="block text-base text-soft">{student.grade}학년</span>
                    </span>
                    <span role="group" aria-label={`${nameFor(student.name)} 출석`} className="flex shrink-0 gap-1.5 phone:w-full">
                      {STATES.map(({ state, label }) => (
                        <button
                          key={label}
                          type="button"
                          aria-pressed={student.state === state}
                          className={`press inline-flex min-h-12 min-w-18 items-center justify-center gap-1 rounded-xl font-semibold text-soft inset-ring inset-ring-rim aria-pressed:text-ink aria-pressed:inset-ring-0 phone:flex-1 ${state ? "aria-pressed:bg-main" : "aria-pressed:bg-line"}`}
                          onClick={() =>
                            student.state !== state &&
                            save(student, { state, attitude: student.attitude }, "", { state })
                          }
                        >
                          {student.state === state && <Icon name="check" className="size-4.5" />}
                          {label}
                        </button>
                      ))}
                    </span>
                    {student.state && (
                      <span role="group" aria-label={`${nameFor(student.name)} 예배 태도`} className="flex w-full items-center gap-1.5 pl-13 phone:pl-0">
                        <span className="mr-auto text-soft">태도</span>
                        {ATTITUDES.map(({ score, label }) => {
                          const next = student.attitude === score ? null : score;
                          return (
                            <button
                              key={score}
                              type="button"
                              aria-pressed={student.attitude === score}
                              className="press min-h-11 min-w-18 rounded-xl px-2.5 text-base font-medium whitespace-nowrap text-soft inset-ring inset-ring-rim aria-pressed:bg-leaf-deep aria-pressed:font-semibold aria-pressed:text-ink aria-pressed:inset-ring-0"
                              onClick={() =>
                                save(student, { state: student.state, attitude: next }, "/attitude", { score: next })
                              }
                            >
                              {label}
                            </button>
                          );
                        })}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </>
        );
      }}
    </Loaded>
  );
}
