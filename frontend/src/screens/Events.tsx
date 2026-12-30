import { useEffect, useState } from "react";
import { type Church, type Me, call, post } from "../api";
import { Icon } from "../icons";
import { periodOf } from "../meals";
import { LinkTabs, Stage } from "../Stage";
import { Button, Field, LinkButton, Loaded, Notice, Section, koreanDate, shortDate, todayInKorea, useAction, useLoad, useToast } from "../ui";
import { Calendar } from "./events/Calendar";
import { EventScreen } from "./events/EventScreen";
import { ManageEvent } from "./events/Manage";
import { PlanImport } from "./events/PlanImport";
import { PlanResult } from "./events/PlanResult";
import { CALENDAR, IMPORT, VIEWS, lastSeen, saveView, savedView } from "./events/plan";
import { StepPicker } from "./events/StepPicker";
import { type PlannedEvent, type Planner, STEPS, type Signup, type Step, type Task, isOn } from "./events/event";
import { Chip, OFFER_STATES } from "./orders/order";
import { Lessons } from "./wiki/Lessons";

/** 행사 목록과 캘린더, 행사 한 건. '행사 신청' 기능을 끈 교회에서는 할 일과 문서만 한 화면에 나온다. */
export function EventsScreen({ church, me, rest }: { church: Church; me: Me; rest: string[] }) {
  const [load, reload] = useLoad<Planner>("/events");
  const signups = church.modules.includes("events");
  const view = rest[0] === "list" || rest[0] === "calendar" ? rest[0] : rest.length === 0 ? savedView() : null;
  useEffect(() => {
    if (view) saveView(view);
  }, [view]);
  const tabs = (
    <LinkTabs
      label="행사 보기"
      tabs={[
        { href: "#/events/list", name: VIEWS.list, current: view === "list" },
        { href: CALENDAR, name: VIEWS.calendar, current: view === "calendar" },
      ]}
    />
  );
  if (view === "calendar") {
    const [, at = lastSeen(), importId] = rest;
    if (at === "import")
      return (
        <Stage title={importId ? "등록 결과" : "일정표 등록"} back={importId ? IMPORT : CALENDAR} backName={importId ? "일정표 등록" : "캘린더"} scrollKey={`import/${importId}`}>
          {importId ? <PlanResult id={importId} signups={signups} onEvents={reload} /> : <PlanImport />}
        </Stage>
      );
    const shown = /^\d{4}(-(0[1-9]|1[0-2]))?$/.test(at) ? at : lastSeen();
    return (
      <Stage title="행사" tabs={tabs} scrollKey={shown.length > 4 ? "month" : "year"}>
        <Calendar church={church} at={shown} onEvents={reload} />
      </Stage>
    );
  }
  const [id, ...inside] = view ? [] : rest;
  const found = load.state === "ready" ? load.data : undefined;
  const picked = signups && id !== undefined ? found?.events.find((event) => `${event.id}` === id) : undefined;
  if (found && picked) return <EventScreen key={picked.id} church={church} me={me} event={picked} planner={found} rest={inside} reload={reload} />;
  return (
    <Stage title="행사" tabs={tabs} scrollKey="events">
      <Loaded load={load} retry={reload}>
        {(planner) =>
          signups && id !== undefined ? (
            <Notice icon="tent" title="행사를 찾을 수 없습니다.">
              <LinkButton href="#/events/list">행사 목록</LinkButton>
            </Notice>
          ) : signups ? (
            <List planner={planner} reload={reload} />
          ) : (
            <Tasks planner={planner} me={me} reload={reload} />
          )
        }
      </Loaded>
    </Stage>
  );
}

/** 할 일과 문서만 쓰는 교회의 화면. */
const Tasks = ({ planner, me, reload }: { planner: Planner; me: Me; reload: () => Promise<void> }) => (
  <div className="mx-auto w-full max-w-180">
    {planner.events.map((event) => (
      <Section key={event.id} icon="tent" title={event.name}>
        <ManageEvent event={event} me={me} refresh={reload} />
        <EventCard event={event} planner={planner} reload={reload} />
      </Section>
    ))}
    <Section title="새 행사">
      <NewEvent connected={planner.connected} onAdded={reload} />
    </Section>
  </div>
);

function List({ planner, reload }: { planner: Planner; reload: () => Promise<void> }) {
  const today = todayInKorea();
  const over = (event: PlannedEvent) => (event.ends_on ?? event.held_on) < today;
  const coming = planner.events.filter((event) => !over(event)).reverse();
  const past = planner.events.filter(over);
  return (
    <div className="w-full max-w-208">
      <Section title="준비하는 행사">
        {coming.length === 0 && <p className="border-y border-line py-6 text-soft">준비하는 행사가 없습니다. 아래에서 이름과 날짜를 적으면 신청 양식부터 후기까지 한곳에서 준비합니다.</p>}
        <ul className="divide-y divide-line border-y border-line empty:hidden">
          {coming.map((event) => (
            <Row key={event.id} event={event} chips={<Progress event={event} />} />
          ))}
        </ul>
      </Section>
      <Section title="새 행사">
        <NewEvent
          connected={planner.connected}
          picks
          onAdded={async (id) => {
            await reload();
            location.hash = `#/events/${id}`;
          }}
        />
      </Section>
      {past.length > 0 && (
        <Section title="지난 행사">
          <ul className="divide-y divide-line border-y border-line">
            {past.map((event) => (
              <Row key={event.id} event={event} />
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}

const Row = ({ event, chips }: { event: PlannedEvent; chips?: React.ReactNode }) => (
  <li>
    <a href={`#/events/${event.id}`} className="flex min-h-18 flex-wrap items-center gap-x-3 gap-y-2 rounded-xl px-2 py-3 leading-snug hover:bg-paper">
      <span className="min-w-52 flex-1">
        <span className="block text-lg leading-snug font-semibold">{event.name}</span>
        <span className="mt-0.5 block text-soft">
          {event.ends_on ? periodOf({ starts_on: event.held_on, ends_on: event.ends_on }) : koreanDate(event.held_on)}
          {event.place && `, ${event.place}`}
        </span>
      </span>
      {chips}
      <Icon name="chevron-right" className="size-5.5 text-edge phone:hidden" />
    </a>
  </li>
);

/** 준비하는 행사의 신청 상태. */
function Progress({ event: { id, steps } }: { event: PlannedEvent }) {
  const [load] = useLoad<Signup>(`/events/${id}/signup`);
  if (load.state !== "ready") return null;
  const { state, notices_approved, can_edit, ...period } = load.data;
  return (
    <span className="flex flex-wrap gap-2">
      {isOn(period) ? (
        <Chip tone="leaf">진행 중</Chip>
      ) : (
        steps.includes("signup") && <Chip tone={state === "open" ? "leaf" : "plain"}>{state ? `신청 ${OFFER_STATES[state]}` : "신청 양식 없음"}</Chip>
      )}
      {steps.includes("notices") && can_edit && state !== null && state !== "draft" && !notices_approved && (
        <Chip tone="sun" icon="triangle-alert">
          공지 승인 필요
        </Chip>
      )}
    </span>
  );
}

/** picks이면 준비 단계를 함께 고른다. */
function NewEvent({ connected, picks = false, onAdded }: { connected: boolean; picks?: boolean; onAdded: (id: number) => unknown }) {
  const [name, setName] = useState("");
  const [heldOn, setHeldOn] = useState(todayInKorea);
  const [steps, setSteps] = useState<Step[]>([...STEPS]);
  const toast = useToast();
  const { busy, run } = useAction();
  return (
    <form
      className="card space-y-4 p-6 phone:p-5"
      onSubmit={(submitted) => {
        submitted.preventDefault();
        void run(async () => {
          const { id } = await post<{ id: number }>("/events", { name, held_on: heldOn, steps });
          toast({ text: `${name} 행사와 할 일을 만들었습니다.` });
          setName("");
          setSteps([...STEPS]);
          await onAdded(id);
        });
      }}
    >
      <Field label="행사 이름" placeholder="겨울캠프" required maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
      <Field label="행사 날짜" type="date" required value={heldOn} onChange={(e) => setHeldOn(e.target.value)} />
      {picks && <StepPicker value={steps} onChange={setSteps} />}
      {!connected && <p className="leading-snug text-soft">행사 문서용 구글 드라이브가 연결되지 않아 문서 폴더 없이 등록합니다. 폴더는 연결한 뒤에 만들 수 있습니다.</p>}
      <Button type="submit" icon="plus" disabled={busy}>
        행사 등록
      </Button>
    </form>
  );
}

export function EventCard({ event, planner: { teachers, connected }, reload }: { event: PlannedEvent; planner: Planner; reload: () => Promise<void> }) {
  const [showFiles, setShowFiles] = useState(false);
  const [title, setTitle] = useState("");
  const { busy, run } = useAction();
  const toast = useToast();
  const remove = (task: Task) =>
    run(async () => {
      const { id, title: name, owner_id, due_on, done, step } = task;
      await call("DELETE", `/event-tasks/${id}`);
      await reload();
      const undo = () =>
        void run(async () => {
          await post(`/events/${event.id}/tasks`, { title: name, owner_id, due_on, done, step });
          await reload();
        });
      toast({ text: "할 일을 삭제했습니다.", undo });
    });
  const save = (task: Task, change: Partial<Task>) =>
    run(async () => {
      const { title: name, owner_id, due_on, done } = { ...task, ...change };
      await call("PUT", `/event-tasks/${task.id}`, { title: name, owner_id, due_on, done });
      await reload();
    });

  return (
    <div className="card p-6 phone:p-5">
      <p className="mb-3 text-soft">{koreanDate(event.held_on)}</p>
      <ul className="divide-y divide-line">
        {event.tasks.map((task) => (
          <li key={task.id} className="flex flex-wrap items-center gap-3 py-2">
            <label className="flex min-h-11 min-w-48 flex-1 items-center gap-3">
              <input
                type="checkbox"
                className="size-6 shrink-0 accent-button"
                checked={task.done}
                disabled={busy}
                onChange={(e) => void save(task, { done: e.target.checked })}
              />
              <span className={task.done ? "text-soft line-through" : ""}>
                <b className="font-semibold">{task.title}</b>
                <span className="block text-soft">{shortDate(task.due_on)}까지</span>
              </span>
            </label>
            <select
              aria-label={`${task.title} 담당자`}
              className="field w-auto max-w-40 px-2"
              value={task.owner_id ?? ""}
              disabled={busy}
              onChange={(e) => void save(task, { owner_id: e.target.value ? Number(e.target.value) : null })}
            >
              <option value="">담당자 없음</option>
              {teachers.map((teacher) => (
                <option key={teacher.id} value={teacher.id}>
                  {teacher.name}
                </option>
              ))}
            </select>
            <Button tone="text" icon="trash-2" className="-ml-2 font-normal text-soft" aria-label={`${task.title} 삭제`} disabled={busy} onClick={() => void remove(task)}>
              삭제
            </Button>
          </li>
        ))}
      </ul>
      <Lessons event={event} onAdded={reload} />
      <form
        className="mt-3 flex items-end gap-2"
        onSubmit={(submitted) => {
          submitted.preventDefault();
          void run(async () => {
            await post(`/events/${event.id}/tasks`, { title, owner_id: null, due_on: event.held_on });
            setTitle("");
            await reload();
          });
        }}
      >
        <div className="flex-1">
          <Field label="할 일 추가" required maxLength={60} value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <Button type="submit" tone="plain" disabled={busy}>
          추가
        </Button>
      </form>
      {event.folder_id === null ? (
        <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2 text-soft">
          <p className="min-w-52 flex-1 leading-snug">{connected ? "아직 이 행사의 문서 폴더가 없습니다." : "행사 문서용 구글 드라이브를 연결하면 문서 폴더를 만들 수 있습니다. 연결은 관리자가 합니다."}</p>
          {connected && (
            <Button
              tone="plain"
              icon="folder"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await post(`/events/${event.id}/folder`);
                  await reload();
                  toast({ text: "드라이브에 행사 폴더를 만들었습니다." });
                })
              }
            >
              드라이브 폴더 만들기
            </Button>
          )}
        </div>
      ) : (
        <>
          <p className="mt-5 mb-3 flex items-center gap-2 text-soft">
            <Icon name="shield-alert" className="size-5" />
            행사 문서에는 아이 이름과 연락처를 쓰지 않습니다.
          </p>
          <div className="flex flex-wrap gap-2">
            <LinkButton icon="file-text" href={`https://docs.google.com/document/create?folder=${event.folder_id}`}>새 문서</LinkButton>
            <LinkButton icon="file-spreadsheet" href={`https://docs.google.com/spreadsheets/create?folder=${event.folder_id}`}>새 표</LinkButton>
            {event.folder_link && (
              <LinkButton icon="folder" href={event.folder_link}>
                드라이브 폴더
              </LinkButton>
            )}
            <Button tone="plain" icon="list-checks" aria-expanded={showFiles} onClick={() => setShowFiles(!showFiles)}>
              문서 목록
            </Button>
          </div>
          {showFiles && <Files eventId={event.id} />}
        </>
      )}
    </div>
  );
}

function Files({ eventId }: { eventId: number }) {
  const [load, reload] = useLoad<{ name: string; link: string | null; has_student_name: boolean }[]>(`/events/${eventId}/files`);
  return (
    <Loaded load={load} retry={reload}>
      {(files) =>
        files.length === 0 ? (
          <p className="mt-4 text-soft">아직 문서가 없습니다.</p>
        ) : (
          <ul className="mt-4 divide-y divide-line">
            {files.map((file) => (
              <li key={file.name}>
                <a
                  href={file.link ?? undefined}
                  target="_blank"
                  rel="noreferrer"
                  className="flex min-h-12 items-center justify-between gap-3 font-semibold"
                >
                  {file.name}
                  {file.has_student_name && (
                    <span className="flex items-center gap-1.5 text-sun-ink">
                      <Icon name="triangle-alert" className="size-5" />
                      제목에 아이 이름 있음
                    </span>
                  )}
                </a>
              </li>
            ))}
          </ul>
        )
      }
    </Loaded>
  );
}
