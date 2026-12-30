import { useState } from "react";
import { type Person, call, post } from "../api";
import { Icon } from "../icons";
import { Private, useHidden } from "../privacy";
import { Button, Field, LinkButton, Loaded, Notice, Section, koreanDate, shortDate, todayInKorea, useAction, useLoad, useToast } from "../ui";

interface Task {
  id: number;
  title: string;
  owner_id: number | null;
  owner: string | null;
  due_on: string;
  done: boolean;
}
interface Event {
  id: number;
  name: string;
  held_on: string;
  folder_id: string;
  folder_link: string | null;
  tasks: Task[];
}
interface Planner {
  connected: boolean;
  events: Event[];
  teachers: Person[];
}

export function EventsScreen() {
  const [load, reload] = useLoad<Planner>("/events");
  return (
    <div className="mx-auto w-full max-w-180">
      <Loaded load={load} retry={reload}>
        {(planner) =>
          planner.connected ? (
            <>
              {planner.events.map((event) => (
                <Section key={event.id} icon="tent" title={event.name}>
                  <EventCard event={event} teachers={planner.teachers} reload={reload} />
                </Section>
              ))}
              <Section title="새 행사">
                <NewEvent reload={reload} />
              </Section>
            </>
          ) : (
            <Notice icon="unplug" title="행사 문서용 구글 드라이브가 아직 연결되지 않았습니다. 관리자의 설정이 필요합니다." />
          )
        }
      </Loaded>
    </div>
  );
}

function NewEvent({ reload }: { reload: () => Promise<void> }) {
  const [name, setName] = useState("");
  const [heldOn, setHeldOn] = useState(todayInKorea);
  const toast = useToast();
  const { busy, run } = useAction();
  return (
    <form
      className="card space-y-4 p-6 phone:p-5"
      onSubmit={(submitted) => {
        submitted.preventDefault();
        void run(async () => {
          await post("/events", { name, held_on: heldOn });
          toast({ text: `${name} 폴더와 할 일을 만들었습니다.` });
          setName("");
          await reload();
        });
      }}
    >
      <Field label="행사 이름" placeholder="겨울캠프" required maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
      <Field label="행사 날짜" type="date" required value={heldOn} onChange={(e) => setHeldOn(e.target.value)} />
      <Button type="submit" icon="plus" disabled={busy}>
        행사 등록
      </Button>
    </form>
  );
}

function EventCard({ event, teachers, reload }: { event: Event; teachers: Person[]; reload: () => Promise<void> }) {
  const [showFiles, setShowFiles] = useState(false);
  const [title, setTitle] = useState("");
  const { busy, run } = useAction();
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
          </li>
        ))}
      </ul>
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
    </div>
  );
}

function Files({ eventId }: { eventId: number }) {
  const hidden = useHidden();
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
                  {hidden && file.has_student_name ? <Private>{null}</Private> : file.name}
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
