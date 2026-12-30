import { type CSSProperties, type ReactNode, useState } from "react";
import { type Church, type Duty, type Me, type Today, call, post } from "../api";
import { Emblem, Icon, type IconName } from "../icons";
import { useOpens } from "../modules";
import { Button, LinkButton, Loaded, monthDay, shortDate, todayInKorea, useAction, useLoad, useToast } from "../ui";
import { Finder } from "./Finder";
import { DUTY, dutyPath } from "./duties";

const QUICK: { href: string; icon: IconName; name: string }[] = [
  { href: "#/attendance", icon: "clipboard-check", name: "출석 체크" },
  { href: "#/children", icon: "pencil", name: "아이 기록" },
  { href: "#/talents", icon: "gem", name: "달란트 지급" },
  { href: "#/upload", icon: "camera", name: "사진 등록" },
  { href: "#/newcomers", icon: "sprout", name: "새 친구" },
  { href: "#/events", icon: "tent", name: "행사 준비" },
];

/** 처음에 보여 주는 확인할 일의 수. 나머지는 '더 보기'를 눌러야 나온다. */
const TODOS_SHOWN = 3;
/** 할 일이 여는 화면의 첫 마디로 그림을 고른다. */
const TODO_ICONS: Record<string, IconName> = {
  connections: "plug",
  updates: "refresh-cw",
  discussions: "lightbulb",
  drive: "folder",
  orders: "wallet",
  captions: "captions",
  events: "tent",
  wiki: "library",
  care: "heart-handshake",
  cover: "calendar-sync",
  sound: "audio-lines",
};

const DAY_MS = 86_400_000;
const daysUntil = (sunday: string) => Math.round((Date.parse(sunday) - Date.parse(todayInKorea())) / DAY_MS);

export function HomeScreen({ church, me }: { church: Church; me: Me }) {
  const [today, reloadToday] = useLoad<Today>("/today");
  const [plan, reloadPlan] = useLoad<Duty[]>("/duties");
  const toast = useToast();
  const opens = useOpens();
  const { busy, run } = useAction();
  const [more, setMore] = useState(false);
  const act = (path: string, text: string) =>
    run(async () => {
      await post(path);
      toast({ text });
      reloadToday();
      reloadPlan();
    });
  const finish = (id: number, text: string) =>
    run(async () => {
      await post(`/todos/${id}/done`);
      const undo = async () => {
        await call("DELETE", `/todos/${id}/done`);
        await reloadToday();
      };
      toast({ text, undo: () => void run(undo) });
      reloadToday();
    });

  const todos = (info: Today): Todo[] => [
    ...(info.backup_problem
      ? [{ id: "backup", icon: "database" as const, text: info.backup_problem, action: <LinkButton href="#/updates/backups">확인</LinkButton> }]
      : []),
    ...info.todos.map((todo) => ({
      id: `todo-${todo.id}`,
      icon: TODO_ICONS[todo.href.split("/")[1] ?? ""] ?? ("list-checks" as const),
      text: todo.title,
      action: (
        <span className="ml-auto flex shrink-0 gap-1">
          {/* 대타 요청에 '완료'가 있으면 수락으로 읽힌다. */}
          {todo.href === "#/cover" ? (
            <Button tone="text" disabled={busy} onClick={() => finish(todo.id, "목록에서 숨겼습니다. 아직 수락 전입니다.")}>
              숨김
            </Button>
          ) : (
            <Button tone="text" disabled={busy} onClick={() => finish(todo.id, "확인한 일을 목록에서 뺐습니다.")}>
              완료
            </Button>
          )}
          <LinkButton href={todo.href}>확인</LinkButton>
        </span>
      ),
    })),
    ...info.greetings.map((person) => ({
      id: `greet-${person.id}`,
      icon: "message-square-text" as const,
      text: `${person.name} 선생님께 안부를 전해 주세요`,
      note: `사역 시작 ${monthDay(person.serves_from)}`,
      action: (
        <Button
          tone="plain"
          disabled={busy}
          onClick={() => act(`/manittos/${person.id}/greeted`, "안부 전달을 기록했습니다.")}
        >
          전달 완료
        </Button>
      ),
    })),
    // 대타 기능을 켠 교회에서는 같은 요청이 맡을 수 있는 선생님의 할 일로 나온다.
    ...(church.modules.includes("roster") ? [] : info.swaps).map((duty) => ({
      id: `swap-${duty.held_on}-${duty.kind}`,
      icon: "refresh-cw" as const,
      text: `${DUTY[duty.kind].name} 순서를 맡아 줄 선생님을 찾습니다`,
      note: shortDate(duty.held_on),
      action: (
        <Button
          tone="plain"
          disabled={busy}
          onClick={() => act(`${dutyPath(duty)}/take`, "순서를 맡았습니다. 감사합니다.")}
        >
          교체 수락
        </Button>
      ),
    })),
    ...(info.photo_questions > 0
      ? [
          {
            id: "photos",
            icon: "scan-face" as const,
            text: `이름 확인이 필요한 사진이 ${info.photo_questions}장 있습니다`,
            action: <LinkButton href="#/review">확인</LinkButton>,
          },
        ]
      : []),
    ...(info.newcomers > 0
      ? [
          {
            id: "newcomers",
            icon: "sprout" as const,
            text: `환영 과정 중인 새 친구가 ${info.newcomers}명 있습니다`,
            action: <LinkButton href="#/newcomers">확인</LinkButton>,
          },
        ]
      : []),
  ];

  const quick = QUICK.filter(({ href }) => opens(href));
  const left = today.state === "ready" ? daysUntil(today.data.sunday) : null;
  return (
    <div className="mx-auto w-full max-w-204 pb-4 phone:pb-26">
      <div className="mb-5 text-center phone:mb-4 phone:text-left">
        <Emblem logo={church.logo} className="mx-auto size-9 phone:hidden" />
        <h1 className="text-[2.375rem] leading-tight font-bold tracking-tighter phone:text-[1.75rem]">{me.name} 선생님, 안녕하세요</h1>
        <p className="min-h-7 text-soft">
          {left === 0 ? "오늘은 주일입니다." : left !== null && `이번 주일까지 ${left}일 남았습니다.`}
        </p>
      </div>
      <Finder church={church} me={me} />
      {/* 숨긴 화면이 있으면 남은 것이 찾기 칸의 너비를 나누어 채운다. */}
      <ul style={{ "--quick": `repeat(${quick.length}, minmax(0, 1fr))` } as CSSProperties} className={`mx-auto mt-3 grid max-w-172 grid-cols-(--quick) ${church.backgrounds.home ? "gap-1.5" : ""} phone:mt-0 phone:grid-cols-3 phone:gap-2`}>
        {quick.map(({ href, icon, name }) => (
          <li key={href}>
            <a
              href={href}
              className={`press flex min-h-18 flex-col items-center justify-center gap-1 rounded-2xl px-1 py-2 text-center leading-snug font-medium hover:bg-white/75 ${church.backgrounds.home ? "bg-white/80" : ""} phone:min-h-22 phone:bg-white/80 phone:shadow-[0_0_0_1px_var(--color-line)]`}
            >
              <Icon name={icon} className="size-6 text-button" />
              {name}
            </a>
          </li>
        ))}
      </ul>
      <Loaded load={today} retry={reloadToday}>
        {(info) => (
          <>
            <Todos list={todos(info)} more={more} onMore={() => setMore(!more)} />
            {opens("#/worship") && (
              <Block title={`${monthDay(info.sunday)} 주일 순서`} href="#/worship">
                {plan.state === "ready" && <Sunday duties={plan.data.filter((duty) => duty.held_on === info.sunday)} me={me} />}
              </Block>
            )}
          </>
        )}
      </Loaded>
      {church.motto && (
        <p lang="en" className="mt-8 hidden text-center font-semibold tracking-wider text-soft phone:block">
          {church.motto}
        </p>
      )}
    </div>
  );
}

interface Todo {
  id: string;
  icon: IconName;
  text: string;
  note?: string;
  action?: ReactNode;
}

const Todos = ({ list, more, onMore }: { list: Todo[]; more: boolean; onMore: () => void }) => (
  <Block title="확인이 필요한 일">
    {list.length === 0 && <li className="px-5 py-4 text-soft">지금은 확인할 일이 없습니다.</li>}
    {list.slice(0, more ? undefined : TODOS_SHOWN).map((todo) => (
      <li key={todo.id} className="flex min-h-16 items-center gap-4 py-2 pr-2.5 pl-5 phone:flex-wrap phone:gap-x-3 phone:gap-y-1 phone:pl-4">
        <Icon name={todo.icon} className="size-5.5 text-button" />
        <p className="min-w-46 flex-1 leading-snug font-semibold">
          {todo.text}
          {todo.note && <span className="ml-3 text-base font-normal text-soft phone:ml-0 phone:block">{todo.note}</span>}
        </p>
        {todo.action}
      </li>
    ))}
    {list.length > TODOS_SHOWN && (
      <li className="p-1.5">
        <Button tone="text" className="w-full" aria-expanded={more} onClick={onMore}>
          {more ? "접기" : `더 보기 ${list.length - TODOS_SHOWN}`}
        </Button>
      </li>
    )}
  </Block>
);

const Block = ({ title, href, children }: { title: string; href?: string; children: ReactNode }) => (
  <section className="mt-5">
    <div className="mb-1.5 flex min-h-11 items-center justify-between px-1">
      <h2 className="text-xl font-bold tracking-tight">{title}</h2>
      {href && (
        <LinkButton tone="text" className="bg-white/80" href={href}>
          전체 순서
        </LinkButton>
      )}
    </div>
    <ul className="divide-y divide-line rounded-3xl bg-white/85 shadow-[0_0_0_1px_var(--color-line),var(--shadow-lift)]">{children}</ul>
  </section>
);

function Sunday({ duties, me }: { duties: Duty[]; me: Me }) {
  if (duties.length === 0) return <li className="px-5 py-4 text-soft">아직 정해진 순서가 없습니다.</li>;
  return duties.map((duty) => (
    <li key={duty.kind} className="flex min-h-14 items-center gap-4 px-5 py-2">
      <Icon name={DUTY[duty.kind].icon} className="size-5.5 text-button" />
      <span className="w-12 shrink-0 text-soft">{DUTY[duty.kind].name}</span>
      <span className="font-semibold">{duty.teacher} 선생님</span>
      {duty.teacher_id === me.id && <span className="rounded-full bg-leaf px-3 py-0.5 text-base font-semibold">내 순서</span>}
    </li>
  ));
}
