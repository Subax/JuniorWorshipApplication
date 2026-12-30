import { useEffect, useRef, useState } from "react";
import { type Attendee, get } from "../api";
import { Avatar } from "../Stage";
import { matches } from "../hangul";
import { Icon } from "../icons";
import { Private, PrivateInput, useHidden, useNameFor } from "../privacy";
import { Loaded, Notice, Pill, koreanDate, monthDay, todayInKorea, useLoad } from "../ui";
import { useWaiting } from "../waiting";
import { DayPicker, shiftDay, sundayBefore } from "./DayPicker";
import { letterOf } from "./child/student";
import { ATTITUDES, type Mark, STATES } from "./marks";

const came = ({ state }: Mark) => state === "on_time" || state === "late";

const EVERYONE = "";
const NO_CLASS = "반 없음";
const roomOf = (student: Attendee) => student.class_name ?? NO_CLASS;

/** 내가 담임인 반을 앞에 둔다. */
const roomsIn = (students: Attendee[]) =>
  [...new Set([...students.filter((student) => student.mine), ...students.filter((student) => student.class_name), ...students].map(roomOf))];

const isPastDay = (day?: string): day is string => !!day && /^\d{4}-\d\d-\d\d$/.test(day) && !Number.isNaN(Date.parse(day)) && day <= todayInKorea();

/** given은 다른 화면에서 고른 날짜. 결석 돌봄이 비어 있는 주일을 바로 연다. */
export function AttendanceScreen({ given }: { given?: string }) {
  const [day, setDay] = useState(() => (isPastDay(given) ? given : sundayBefore(todayInKorea())));
  /** 직접 고르기 전에는 담임 반을 먼저 보여 준다. */
  const [room, setRoom] = useState<string | null>(null);
  return (
    <div className="mx-auto w-full max-w-204">
      <Days day={day} onPick={setDay} />
      <Sheet key={day} day={day} room={room} onRoom={setRoom} />
    </div>
  );
}

/** 주일은 버튼 한 번으로, 다른 날짜는 달력에서 고른다. */
function Days({ day, onPick }: { day: string; onPick: (day: string) => void }) {
  const [open, setOpen] = useState(false);
  const today = todayInKorea();
  const sunday = sundayBefore(today);
  const near =
    sunday === today
      ? [
          { day: today, label: "이번 주일" },
          { day: shiftDay(today, -7), label: "지난 주일" },
        ]
      : [
          { day: sunday, label: "지난 주일" },
          { day: today, label: "오늘" },
        ];
  const other = near.every((each) => each.day !== day);
  return (
    <div role="group" aria-label="날짜" className="mb-5 flex flex-wrap gap-2">
      {near.map((each) => (
        <Pill key={each.label} pressed={each.day === day} onClick={() => onPick(each.day)}>
          {each.label} <span className="font-normal">{monthDay(each.day)}</span>
        </Pill>
      ))}
      <Pill pressed={other} onClick={() => setOpen(true)}>
        <Icon name="calendar-days" className="size-4.5" />
        {other ? monthDay(day) : "다른 날짜"}
      </Pill>
      {open && (
        <DayPicker
          day={day}
          last={today}
          onClose={() => setOpen(false)}
          onPick={(next) => {
            setOpen(false);
            onPick(next);
          }}
        />
      )}
    </div>
  );
}

function Sheet({ day, room, onRoom }: { day: string; room: string | null; onRoom: (room: string) => void }) {
  const [load, reload] = useLoad<Attendee[]>(`/attendance?held_on=${day}`);
  /** 화면을 연 뒤에 바뀐 값. 저장을 기다리는 값은 그 위에 다시 덮는다. */
  const [marks, setMarks] = useState<Record<number, Mark>>({});
  const [text, setText] = useState("");
  /** '미입력'을 누른 순간의 아이들. 입력하는 동안 줄이 사라져 다른 아이를 누르지 않도록 고정한다. */
  const [missing, setMissing] = useState<Set<number> | null>(null);
  const { keep, kept, settled } = useWaiting();
  const taps = useRef(0);

  const save = (student: Attendee, mark: Mark, what: keyof Mark) => {
    taps.current += 1;
    setMarks((now) => ({ ...now, [student.id]: mark }));
    keep({ student: student.id, day, what, before: student[what], after: mark[what] }, student.name);
  };
  const waitingFor = (id: number): Partial<Mark> =>
    Object.fromEntries(kept.filter((item) => item.day === day && item.student === id).map((item) => [item.what, item.after]));

  // 보관했던 것이 정리되면 그동안 다른 선생님이 바꾼 값까지 서버 기준으로 다시 읽는다.
  const seen = useRef(settled);
  useEffect(() => {
    if (seen.current === settled) return;
    seen.current = settled;
    let here = true;
    const read = async (): Promise<void> => {
      const turn = taps.current;
      const fresh = await get<Attendee[]>(`/attendance?held_on=${day}`).catch(() => null);
      if (!here || !fresh) return;
      if (turn !== taps.current) return read();
      setMarks(Object.fromEntries(fresh.map(({ id, state, attitude }) => [id, { state, attitude }])));
    };
    void read();
    return () => {
      here = false;
    };
  }, [settled, day]);

  return (
    <Loaded load={load} retry={reload}>
      {(saved) => {
        if (saved.length === 0) return <Notice icon="smile" title="아직 등록된 학생이 없습니다." />;
        const all = saved.map((student) => ({ ...student, ...marks[student.id], ...waitingFor(student.id) }));
        const rooms = roomsIn(all);
        const chosen = room !== null && (room === EVERYONE || rooms.includes(room)) ? room : all.some((student) => student.mine) ? rooms[0]! : EVERYONE;
        const students = all.filter((student) => chosen === EVERYONE || roomOf(student) === chosen);
        const blank = students.filter((student) => student.state === null);
        const absent = students.filter((student) => student.state === "absent").length;
        const shown = students.filter((student) => matches(student.name, text) && (missing === null || missing.has(student.id)));
        const pick = (next: string) => {
          setMissing(null);
          onRoom(next);
        };
        return (
          <>
            {rooms.length > 1 && (
              <div role="group" aria-label="반" className="mb-5 flex flex-wrap gap-2">
                {rooms.map((each) => (
                  <Pill key={each} pressed={each === chosen} onClick={() => pick(each)}>
                    {each}
                  </Pill>
                ))}
                <Pill pressed={chosen === EVERYONE} onClick={() => pick(EVERYONE)}>
                  전체 {all.length}
                </Pill>
              </div>
            )}
            <h2 className="text-[1.75rem] leading-tight font-bold tracking-tight">
              {students.length}명 중 {students.filter(came).length}명 출석
              {absent > 0 && `, ${absent}명 결석`}
            </h2>
            <p className="mt-1 text-soft">{koreanDate(day)}. 누르면 바로 저장되고, 한 번 더 누르면 지워집니다.</p>
            <div className="mt-4 mb-3 flex flex-wrap gap-2">
              <div className="min-w-40 flex-1">
                <PrivateInput type="search" aria-label="아이 찾기" placeholder="이름이나 초성" value={text} onChange={(e) => setText(e.target.value)} />
              </div>
              {blank.length > 0 || missing ? (
                <Pill
                  pressed={missing !== null}
                  className={blank.length > 0 ? "bg-sun font-semibold text-sun-ink inset-ring-sun-ink/40 aria-pressed:bg-sun aria-pressed:inset-ring-2 aria-pressed:inset-ring-sun-ink" : ""}
                  onClick={() => setMissing(missing ? null : new Set(blank.map((student) => student.id)))}
                >
                  <Icon name={missing ? "check" : "circle-dashed"} className="size-4.5" />
                  미입력 {blank.length}명
                </Pill>
              ) : (
                <p className="flex min-h-11.5 items-center gap-1.5 px-2 font-semibold text-button">
                  <Icon name="circle-check" className="size-5" />
                  모두 입력했습니다
                </p>
              )}
            </div>
            {shown.length === 0 ? (
              <p className="border-t border-line py-8 text-center text-soft">찾는 이름이 없습니다.</p>
            ) : (
              <ul className="divide-y divide-line border-t border-line">
                {shown.map((student) => (
                  <AttendanceRow
                    key={student.id}
                    student={student}
                    onState={(state) => save(student, { state, attitude: student.attitude }, "state")}
                    onAttitude={(score) => save(student, { state: student.state, attitude: score }, "attitude")}
                  />
                ))}
              </ul>
            )}
          </>
        );
      }}
    </Loaded>
  );
}

/** 아이 한 명의 줄. 태도 버튼은 출석하기 전에도 자리를 차지해서, 누르는 동안 아래 이름이 밀리지 않는다. */
export function AttendanceRow({
  student,
  onState,
  onAttitude,
}: {
  student: Attendee;
  onState: (state: Attendee["state"]) => void;
  onAttitude: (score: number | null) => void;
}) {
  const hidden = useHidden();
  const nameFor = useNameFor();
  const here = came(student);
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 py-3">
      <span className="phone:hidden">
        <Avatar id={student.id} letter={hidden ? "" : letterOf(student.name)} />
      </span>
      <span className="mr-auto min-w-20 leading-snug phone:flex-1">
        <span className="block font-semibold">
          <Private>{student.name}</Private>
        </span>
        <span className="block text-base text-soft">{student.class_name ?? `${student.grade}학년`}</span>
      </span>
      <span role="group" aria-label={`${nameFor(student.name)} 출석`} className="flex shrink-0 gap-1.5 phone:gap-1">
        {STATES.map(({ state, label, look }) => (
          <button
            key={label}
            type="button"
            aria-pressed={student.state === state}
            className={`press inline-flex min-h-12 min-w-19 items-center justify-center gap-1 rounded-xl font-semibold text-soft inset-ring inset-ring-rim aria-pressed:text-ink aria-pressed:inset-ring-0 phone:min-w-17 ${look}`}
            onClick={() => onState(student.state === state ? null : state)}
          >
            {student.state === state && <Icon name="check" className="size-4.5" />}
            {label}
          </button>
        ))}
      </span>
      <span
        role="group"
        aria-label={`${nameFor(student.name)} 예배 태도`}
        className="flex items-center gap-1.5 border-l border-line pl-3 tight:w-full tight:border-0 tight:pl-13 phone:gap-1 phone:pl-0"
      >
        <span className="mr-1 whitespace-nowrap text-soft tight:mr-auto">태도</span>
        {ATTITUDES.map(({ score, label }) => {
          const picked = here && student.attitude === score;
          return (
            <button
              key={score}
              type="button"
              disabled={!here}
              aria-pressed={picked}
              className="press min-h-11 min-w-17 shrink-0 rounded-xl px-2.5 text-base font-medium phone:min-w-14 phone:px-1.5 phone:grow whitespace-nowrap text-soft inset-ring inset-ring-rim aria-pressed:bg-leaf-deep aria-pressed:font-semibold aria-pressed:text-ink aria-pressed:inset-ring-0"
              onClick={() => onAttitude(picked ? null : score)}
            >
              {label}
            </button>
          );
        })}
      </span>
    </li>
  );
}
