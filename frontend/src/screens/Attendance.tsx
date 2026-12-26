import { useRef, useState } from "react";
import { type Attendee, call, get } from "../api";
import { Field, Loaded, Notice, koreanDate, messageOf, todayInKorea, useLoad, useToast } from "../ui";

const STATES = [
  { state: "on_time", label: "정시" },
  { state: "late", label: "지각" },
  { state: null, label: "결석" },
] as const;

const ATTITUDES = [
  { score: 3, emoji: "🌟", label: "아주 좋아요" },
  { score: 2, emoji: "😊", label: "좋아요" },
  { score: 1, emoji: "🌱", label: "노력해요" },
];

type Mark = Pick<Attendee, "state" | "attitude">;

export function AttendanceScreen() {
  const [day, setDay] = useState(todayInKorea);
  return (
    <div className="mx-auto max-w-2xl">
      <Field
        label="날짜"
        type="date"
        max={todayInKorea()}
        value={day}
        onChange={(e) => e.target.value && setDay(e.target.value)}
      />
      <Sheet key={day} day={day} />
    </div>
  );
}

function Sheet({ day }: { day: string }) {
  const [load, reload] = useLoad<Attendee[]>(`/attendance?held_on=${day}`);
  /** 서버의 답을 기다리지 않고 먼저 보여 주는 변경. 실패하면 지운다. */
  const [marks, setMarks] = useState<Record<number, Mark>>({});
  const [text, setText] = useState("");
  const [onlyMissing, setOnlyMissing] = useState(false);
  const toast = useToast();
  /** 빠르게 두 번 고쳐도 누른 순서대로 저장한다. */
  const queue = useRef(Promise.resolve());

  const save = (student: Attendee, mark: Mark, path: string, change: object) => {
    setMarks((now) => ({ ...now, [student.id]: mark }));
    queue.current = queue.current.then(async () => {
      try {
        await call("PUT", `/attendance/${student.id}${path}`, { held_on: day, ...change });
      } catch (error) {
        toast({ text: `${student.name}: ${messageOf(error)}` });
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
        if (saved.length === 0) return <Notice emoji="🙂" title="아직 등록된 학생이 없습니다." />;
        const students = saved.map((student) => ({ ...student, ...marks[student.id] }));
        const arrived = students.filter((student) => student.state).length;
        const shown = students.filter(
          (student) => student.name.includes(text.trim()) && !(onlyMissing && student.state),
        );
        return (
          <>
            <h1 className="mt-6 text-2xl font-extrabold">{arrived}명 출석</h1>
            <p className="mb-4 text-soft">
              {koreanDate(day)}, 전체 {students.length}명
            </p>
            <div className="mb-4 flex items-end gap-2">
              <div className="flex-1">
                <Field label="이름 찾기" type="search" autoComplete="off" value={text} onChange={(e) => setText(e.target.value)} />
              </div>
              <button
                type="button"
                aria-pressed={onlyMissing}
                className="press min-h-12 rounded-xl border border-line bg-white px-4 font-semibold aria-pressed:border-main aria-pressed:bg-main"
                onClick={() => setOnlyMissing(!onlyMissing)}
              >
                안 온 학생 {students.length - arrived}
              </button>
            </div>
            {shown.length === 0 ? (
              <p className="rounded-3xl bg-white p-5">
                {text.trim() ? "찾는 이름이 없습니다." : "🎉 모두 출석했습니다."}
              </p>
            ) : (
              <ul className="divide-y divide-line rounded-3xl bg-white px-4">
                {shown.map((student) => (
                  <li key={student.id} className="flex flex-wrap items-center justify-between gap-3 py-2">
                    <span>
                      <b>{student.name}</b> <span className="text-soft">{student.grade}학년</span>
                    </span>
                    <span role="group" aria-label={`${student.name} 출석`} className="flex shrink-0 gap-1">
                      {STATES.map(({ state, label }) => (
                        <button
                          key={label}
                          type="button"
                          aria-pressed={student.state === state}
                          className="press min-h-12 min-w-14 rounded-xl border border-line font-semibold text-soft aria-pressed:border-main aria-pressed:bg-main aria-pressed:text-ink"
                          onClick={() =>
                            student.state !== state &&
                            save(student, { state, attitude: student.attitude }, "", { state })
                          }
                        >
                          {label}
                        </button>
                      ))}
                    </span>
                    {student.state && (
                      <span role="group" aria-label={`${student.name} 예배 태도`} className="flex w-full gap-1">
                        {ATTITUDES.map(({ score, emoji, label }) => {
                          const next = student.attitude === score ? null : score;
                          return (
                            <button
                              key={score}
                              type="button"
                              aria-pressed={student.attitude === score}
                              className="press min-h-12 flex-1 rounded-xl border border-line text-sm font-semibold text-soft aria-pressed:border-main aria-pressed:bg-paper aria-pressed:text-ink"
                              onClick={() =>
                                save(student, { state: student.state, attitude: next }, "/attitude", { score: next })
                              }
                            >
                              {emoji} {label}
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
