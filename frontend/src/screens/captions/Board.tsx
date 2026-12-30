import type { Me } from "../../api";
import { Icon, type IconName } from "../../icons";
import { useOpens } from "../../modules";
import { LinkButton, Loaded, Section, monthDay, shortDate, todayInKorea, useLoad, usePolling } from "../../ui";
import { StudioLine } from "./desk";
import { type Prepared, STATES, type State, type StudioState, hrefTo, preparedText } from "./week";

interface Item {
  kind: "captions" | "songs" | "order" | "tablets" | "sound";
  name: string;
  ready: boolean;
  detail: string;
  todo: string | null;
  href: string;
}
interface Sunday {
  held_on: string;
  ready: boolean;
  items: Item[];
}
interface Weeks {
  weeks: { held_on: string; state: State; title: string | null; checks_left: number; confirmed: boolean; ready: Prepared | null; slides: number; songs: number }[];
  can_edit: boolean;
  studio: StudioState;
}

const BOARD_MS = 20_000;
const ICONS: Record<Item["kind"], IconName> = { captions: "captions", songs: "music", order: "calendar-days", tablets: "tablet", sound: "audio-lines" };
const WHO: Partial<Record<Item["kind"], string>> = { tablets: "관리자 선생님이 확인합니다.", sound: "방송반이 확인합니다.", order: "순서를 맡은 선생님이 확인합니다." };

const DAY_MS = 86_400_000;
function untilText(day: string) {
  const left = Math.round((Date.parse(day) - Date.parse(todayInKorea())) / DAY_MS);
  return left === 0 ? "오늘 예배입니다." : `${left}일 남았습니다.`;
}

/** 이번 주일에 무엇이 준비됐고 다음에 무엇을 하면 되는지. */
export function Board({ me }: { me: Me }) {
  const [sunday, reloadSunday] = useLoad<Sunday>("/sunday");
  const [weeks, reloadWeeks] = useLoad<Weeks>("/captions");
  usePolling(() => Promise.all([reloadSunday(), reloadWeeks()]), BOARD_MS);
  const canEdit = weeks.state === "ready" && weeks.data.can_edit;
  return (
    <div className="mx-auto w-full max-w-180 pb-4">
      <Loaded load={sunday} retry={reloadSunday}>
        {(board) => <ThisSunday board={board} me={me} canEdit={canEdit} />}
      </Loaded>
      <Loaded load={weeks} retry={reloadWeeks}>
        {(info) => <WeekList {...info} />}
      </Loaded>
    </div>
  );
}

function ThisSunday({ board, me, canEdit }: { board: Sunday; me: Me; canEdit: boolean }) {
  // 자막은 교역자와 방송반이, 태블릿은 관리자가, 음향은 방송반이 확인한다. 할 수 없는 일에는 버튼 대신 맡은 사람을 적는다.
  const crew = me.role === "admin" || me.roles.includes("broadcast");
  const opens = useOpens();
  const mine = ({ kind, href }: Item) => opens(href) && (kind === "tablets" ? me.role === "admin" : kind === "sound" ? crew : kind === "order" || canEdit);
  const next = board.items.find((item) => !item.ready);
  return (
    <>
      <h2 className="text-[1.625rem] leading-tight font-bold tracking-tight">{monthDay(board.held_on)} 주일 예배</h2>
      <p className="mt-1 text-soft">{untilText(board.held_on)}</p>
      {next ? (
        <section aria-label="지금 할 일" className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-4 rounded-3xl p-6 shadow-[0_0_0_1px_var(--color-rim),var(--shadow-lift)] phone:p-5">
          <span className="grid size-14 shrink-0 place-items-center rounded-full bg-main">
            <Icon name={ICONS[next.kind]} className="size-7" />
          </span>
          <div className="min-w-48 flex-1 leading-snug">
            <p className="text-soft">지금 할 일</p>
            <p className="text-[1.375rem] font-bold tracking-tight">{next.todo}</p>
            <p>{next.detail}</p>
            {!mine(next) && <p className="text-soft">{WHO[next.kind] ?? "교역자와 방송반이 진행합니다."}</p>}
          </div>
          {mine(next) && (
            <LinkButton tone="solid" icon="arrow-right" href={next.href} className="min-h-13 px-7 phone:w-full">
              이동
            </LinkButton>
          )}
        </section>
      ) : (
        <p className="mt-4 flex items-center gap-3 rounded-3xl bg-leaf p-6 text-[1.375rem] leading-snug font-bold tracking-tight">
          <Icon name="circle-check" className="size-8 text-button" />
          주일 준비를 모두 마쳤습니다
        </p>
      )}
      <ul className="mt-4 divide-y divide-line border-y border-line">
        {board.items.map((item) => (
          <li key={item.kind}>
            <Line item={item} open={opens(item.href) && (item.kind !== "tablets" || me.role === "admin")} />
          </li>
        ))}
      </ul>
    </>
  );
}

function Line({ item, open }: { item: Item; open: boolean }) {
  const look = "flex min-h-16 items-center gap-4 rounded-xl px-2 py-2 leading-snug";
  const inside = (
    <>
      <Icon name={ICONS[item.kind]} className="size-6 text-button" />
      <span className="min-w-0 flex-1">
        <b className="font-semibold">{item.name}</b>
        <span className="block text-soft">{item.detail}</span>
      </span>
      <span className={`inline-flex items-center gap-1.5 rounded-full px-3 text-base leading-8 font-medium whitespace-nowrap ${item.ready ? "bg-leaf" : "bg-sun text-sun-ink"}`}>
        <Icon name={item.ready ? "circle-check" : "triangle-alert"} className="size-4.5" />
        {item.ready ? "준비됨" : "준비 전"}
      </span>
      {open && <Icon name="chevron-right" className="size-5.5 text-edge" />}
    </>
  );
  return open ? (
    <a href={item.href} className={`${look} hover:bg-paper`}>
      {inside}
    </a>
  ) : (
    <div className={look}>{inside}</div>
  );
}

const WeekList = ({ weeks, can_edit, studio }: Weeks) => (
  <Section title="주일마다의 자막" icon="captions">
    <div className="mb-3">
      <StudioLine studio={studio} />
    </div>
    {can_edit && (
      <div className="mb-3 flex flex-wrap gap-2">
        <LinkButton icon="plus" href="#/captions/add">
          원고 등록
        </LinkButton>
        <LinkButton icon="link" href="#/captions/links">
          목사님 원고 링크
        </LinkButton>
      </div>
    )}
    {weeks.length === 0 ? (
      <p className="border-y border-line py-5 text-soft">
        아직 원고가 없습니다. {can_edit ? "카톡으로 받은 송리스트나 설교 자료를 '원고 등록'에 붙여 넣어 주세요." : "교역자나 방송반이 원고를 등록하면 여기에 나옵니다."}
      </p>
    ) : (
      <ul className="divide-y divide-line border-y border-line">
        {weeks.map((week) => (
          <li key={week.held_on}>
            <a href={hrefTo(week.held_on)} className="flex min-h-18 flex-wrap items-center gap-x-4 gap-y-1 rounded-xl px-2 py-2.5 leading-snug hover:bg-paper">
              <span className="min-w-56 flex-1">
                <b className="font-semibold">{shortDate(week.held_on)}</b>
                <span className="block text-soft">
                  {week.title ?? "설교 자료 없음"}, 찬양 {week.songs}곡, 말씀 {week.slides}장
                  {week.ready && <span className="block">{preparedText(week.ready)}</span>}
                </span>
              </span>
              <span className="flex flex-wrap items-center gap-2">
                {week.checks_left > 0 && <span className="rounded-full bg-sun px-3 text-base leading-8 font-semibold text-sun-ink">확인할 곳 {week.checks_left}</span>}
                <span className={`inline-flex items-center gap-1.5 rounded-full px-3 text-base leading-8 font-medium ${week.state === "ready" ? "bg-leaf" : "inset-ring inset-ring-rim"}`}>
                  {week.state === "ready" && <Icon name="circle-check" className="size-4.5" />}
                  {week.confirmed && week.state !== "ready" ? "방송실 전달 전" : STATES.find(({ state }) => state === week.state)!.name}
                </span>
              </span>
              <Icon name="chevron-right" className="size-5.5 text-edge phone:hidden" />
            </a>
          </li>
        ))}
      </ul>
    )}
  </Section>
);
