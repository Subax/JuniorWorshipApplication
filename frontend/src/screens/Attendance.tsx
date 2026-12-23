import { useState } from "react";
import { type Attendee, call } from "../api";
import { Field, Loaded, Notice, koreanDate, todayInKorea, useAction, useLoad } from "../ui";

const STATES = [
  { state: "on_time", label: "정시" },
  { state: "late", label: "지각" },
  { state: null, label: "결석" },
] as const;

export function AttendanceScreen() {
  const [day, setDay] = useState(todayInKorea);
  const [load, reload] = useLoad<Attendee[]>(`/attendance?held_on=${day}`);
  const { busy, run } = useAction();
  return (
    <div className="mx-auto max-w-2xl">
      <Field
        label="날짜"
        type="date"
        max={todayInKorea()}
        value={day}
        onChange={(e) => e.target.value && setDay(e.target.value)}
      />
      <Loaded load={load} retry={reload}>
        {(students) =>
          students.length === 0 ? (
            <Notice emoji="🙂" title="아직 등록된 학생이 없습니다." />
          ) : (
            <>
              <h1 className="mt-6 text-2xl font-extrabold">
                {students.filter((s) => s.state).length}명 출석
              </h1>
              <p className="mb-4 text-soft">
                {koreanDate(day)}, 전체 {students.length}명
              </p>
              <ul className="divide-y divide-line rounded-3xl bg-white px-4">
                {students.map((student) => (
                  <li key={student.id} className="flex items-center justify-between gap-3 py-2">
                    <span>
                      <b>{student.name}</b> <span className="text-soft">{student.grade}학년</span>
                    </span>
                    <span role="group" aria-label={`${student.name} 출석`} className="flex shrink-0 gap-1">
                      {STATES.map(({ state, label }) => (
                        <button
                          key={label}
                          type="button"
                          aria-pressed={student.state === state}
                          disabled={busy}
                          className="min-h-12 min-w-14 rounded-xl border border-line font-semibold text-soft aria-pressed:border-main aria-pressed:bg-main aria-pressed:text-ink"
                          onClick={() =>
                            run(async () => {
                              await call("PUT", `/attendance/${student.id}`, { held_on: day, state });
                              reload();
                            })
                          }
                        >
                          {label}
                        </button>
                      ))}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )
        }
      </Loaded>
    </div>
  );
}
