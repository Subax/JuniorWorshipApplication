import { call, post } from "../../api";
import { Icon } from "../../icons";
import { useModule } from "../../modules";
import { Button, todayInKorea, useAction, useLoad, useToast } from "../../ui";
import { WIKI } from "./wiki";

interface Similar {
  page: { id: number; title: string };
  lessons: (Line & { section: string })[];
  /** 행사 페이지와, 이어진 준비물 페이지의 문장. */
  supplies: Line[];
}
interface Line {
  text: string;
  /** 이 문장이 있는 페이지. */
  page_id: number;
}
interface Props {
  event: { id: number; name: string; held_on: string; tasks: { title: string }[] };
  /** 할 일이 늘거나 줄었으므로 행사를 다시 읽는다. */
  onAdded: () => Promise<void>;
}

/** 할 일의 제목은 서버에서 60자로 줄인다. */
const asTask = (text: string) => (text.length <= 60 ? text : `${text.slice(0, 59)}…`);

/** 비슷한 지난 행사의 배운 점과 준비물. 위키를 쓰지 않거나 비슷한 행사가 없으면 아무것도 나오지 않는다. */
export function Lessons(props: Props) {
  const on = useModule("wiki");
  if (!on || props.event.held_on < todayInKorea()) return null;
  return <Found {...props} />;
}

function Found({ event, onAdded }: Props) {
  const [load] = useLoad<Similar | null>(`/wiki/similar?name=${encodeURIComponent(event.name)}&event_id=${event.id}`);
  const { busy, run } = useAction();
  const toast = useToast();
  if (load.state !== "ready" || !load.data) return null;
  const { page, lessons, supplies } = load.data;
  const add = (line: Line) =>
    run(async () => {
      const { id } = await post<{ id: number | null }>(`/wiki/events/${event.id}/tasks`, { page_id: line.page_id, text: line.text });
      await onAdded();
      const undo = () =>
        void run(async () => {
          await call("DELETE", `/event-tasks/${id}`);
          await onAdded();
        });
      toast({ text: "할 일에 등록했습니다.", undo: id === null ? undefined : undo });
    });
  const row = (line: Line, note?: string) => {
    const { text } = line;
    const there = event.tasks.some((task) => task.title === asTask(text));
    return (
      <li key={text} className="flex items-center gap-3 py-1.5 leading-snug">
        <span className="min-w-0 flex-1">
          {note && <span className="block text-soft">{note}</span>}
          {text}
        </span>
        {there ? (
          <span className="flex min-h-11 items-center gap-1.5 px-3 whitespace-nowrap text-soft">
            <Icon name="check" className="size-4.5" />
            등록됨
          </span>
        ) : (
          <Button tone="plain" icon="plus" aria-label={`${text} 할 일 등록`} disabled={busy} onClick={() => add(line)}>
            할 일
          </Button>
        )}
      </li>
    );
  };
  return (
    <section className="mt-5 rounded-3xl bg-paper p-5">
      <h3 className="flex items-center gap-2 text-lg font-bold">
        <Icon name="library" className="size-5.5 text-button" />
        지난 행사에서 배운 점
      </h3>
      <a href={`${WIKI}/${page.id}`} className="inline-flex min-h-11 items-center gap-1 font-semibold text-button underline underline-offset-4">
        {page.title}
        <Icon name="chevron-right" className="size-4.5" />
      </a>
      <ul className="divide-y divide-line">{lessons.map((lesson) => row(lesson, lesson.section))}</ul>
      {supplies.length > 0 && (
        <>
          <h4 className="mt-4 font-semibold">준비물과 업체</h4>
          <ul className="divide-y divide-line">{supplies.map((line) => row(line))}</ul>
        </>
      )}
    </section>
  );
}
