import { useEffect, useState } from "react";
import type { Church } from "../../api";
import { Icon } from "../../icons";
import { IconButton, LinkTabs } from "../../Stage";
import { useWidth } from "../../screen";
import { Button, LinkButton, Loaded, Notice, Picker, Pill, Section, koreanDate, shortDate, todayInKorea, useLoad } from "../../ui";
import { shiftMonth } from "../DayPicker";
import { Chip } from "../orders/order";
import { PlanDialog } from "./PlanDialog";
import {
  CALENDAR, IMPORT, type Item, KINDS, KIND_LIST, type Kind, type YearPlan, bandsOf, inMonth, isIn, keyOf, monthName, monthOf, monthsOf, remember, undatedIn, weeksOf,
  whenOf,
} from "./plan";

const WEEKDAYS = [..."일월화수목금토"];
/** 일정이 가장 많은 주일 칸을 넓게 둔다. */
const COLUMNS = "grid-cols-[minmax(0,1.6fr)_repeat(6,minmax(0,1fr))]";

/** 행사 화면의 캘린더 보기. at은 "2027-08"이면 한 달, "2027"이면 한 해다. */
export function Calendar({ church, at, onEvents }: { church: Church; at: string; onEvents: () => Promise<void> }) {
  const year = Number(at.slice(0, 4));
  const [load, reload] = useLoad<YearPlan>(`/calendar?year=${year}`);
  const [kind, setKind] = useState<Kind | null>(null);
  const [open, setOpen] = useState<Item | "new" | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const { phone } = useWidth();
  const today = todayInKorea();
  const month = at.length > 4 ? at : null;
  const now = month ? monthOf(today) : today.slice(0, 4);
  // 한 달씩 넘긴 기록이 쌓이면 뒤로 가기로 화면을 나갈 수 없다.
  const go = (to: string) => {
    setDay(null);
    location.replace(`${CALENDAR}/${to}`);
  };
  useEffect(() => remember(at), [at]);
  const step = (by: number) => go(month ? shiftMonth(month, by) : `${year + by}`);
  const edits = load.state === "ready" && load.data.can_edit;
  const picked = day && month === monthOf(day) ? day : null;

  return (
    <div className="flex flex-1 flex-col">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-3">
        <div className="flex items-center phone:w-full">
          <IconButton icon="chevron-left" label={month ? "이전 달" : "이전 해"} onClick={() => step(-1)} />
          <h2 aria-live="polite" className="min-w-32 text-center text-xl font-bold tracking-tight tabular-nums">
            {month ? monthName(month) : `${year}년`}
          </h2>
          <IconButton icon="chevron-right" label={month ? "다음 달" : "다음 해"} onClick={() => step(1)} />
          <Button tone="plain" className="ml-2 phone:ml-auto" disabled={at === now && !picked} onClick={() => go(now)}>
            {month ? "오늘" : "올해"}
          </Button>
        </div>
        <LinkTabs
          label="보는 기간"
          tabs={[
            { href: `${CALENDAR}/${month ?? (`${year}` === today.slice(0, 4) ? monthOf(today) : `${year}-01`)}`, name: "월간", current: month !== null },
            { href: `${CALENDAR}/${year}`, name: "연간", current: month === null },
          ]}
        />
        {phone ? (
          <div className="min-w-32 flex-1">
            <Picker label="일정 종류" shown={false} options={[{ value: "", label: "종류 전체" }, ...KIND_LIST.map((value) => ({ value, label: KINDS[value].name }))]} value={kind ?? ""} onChange={(value) => setKind(value || null)} />
          </div>
        ) : (
          <span className="ml-auto">{edits && <Edits onNew={() => setOpen("new")} />}</span>
        )}
      </div>
      <Loaded load={load} retry={reload}>
        {({ items }) => {
          const shown = items.filter((item) => kind === null || item.kind === kind);
          const empty = month !== null && inMonth(items, month).length + undatedIn(items, month).length === 0;
          return (
            <>
              {month && phone && <SmallMonth month={month} items={shown} today={today} picked={picked} onPick={(each) => setDay(each === picked ? null : each)} />}
              {!phone && <Kinds kind={kind} onChange={setKind} />}
              {month && empty && <NextItem items={items} month={month} />}
              {!month && items.every((item) => !item.starts_on.startsWith(at)) ? (
                <Notice icon="calendar-days" title={`${year}년에는 일정이 없습니다.`} />
              ) : !month ? (
                <Year year={year} items={shown} today={today} onOpen={setOpen} />
              ) : phone && empty ? null : phone ? (
                <Agenda month={month} day={picked} items={shown} onOpen={setOpen} onAll={() => setDay(null)} />
              ) : (
                <Month month={month} items={shown} today={today} onOpen={setOpen} />
              )}
              {phone && edits && (
                <div className="mt-6">
                  <Edits onNew={() => setOpen("new")} />
                </div>
              )}
              {open && (
                <PlanDialog
                  item={open === "new" ? null : open}
                  day={picked ?? firstDay(month ?? `${year}-01`, today)}
                  edits={edits}
                  signups={church.modules.includes("events")}
                  onChanged={reload}
                  onSaved={(to) => (month ? to !== month && go(to) : !to.startsWith(at) && go(to.slice(0, 4)))}
                  onEvents={onEvents}
                  onClose={() => setOpen(null)}
                />
              )}
            </>
          );
        }}
      </Loaded>
    </div>
  );
}

const Edits = ({ onNew }: { onNew: () => void }) => (
  <span className="flex flex-wrap gap-2 phone:*:flex-1">
    <LinkButton icon="upload" href={IMPORT}>
      일정표 등록
    </LinkButton>
    <Button icon="plus" onClick={onNew}>
      일정 추가
    </Button>
  </span>
);

/** 새 일정의 첫 날짜. 이달이면 오늘, 다른 달이면 첫 주일이다. */
const firstDay = (month: string, today: string) => (monthOf(today) === month ? today : weeksOf(month).flat().find((day, index) => index % 7 === 0 && monthOf(day) === month)!);

/** 종류를 고르면 그 종류만 남는다. 달력에 쓴 색의 설명도 겸한다. */
const Kinds = ({ kind, onChange }: { kind: Kind | null; onChange: (kind: Kind | null) => void }) => (
  <div role="group" aria-label="일정 종류" className="mt-4 mb-4 flex flex-wrap gap-2 phone:gap-1.5">
    <Pill pressed={kind === null} onClick={() => onChange(null)}>
      전체
    </Pill>
    {KIND_LIST.map((each) => (
      <Pill key={each} pressed={kind === each} className="pl-2.5" onClick={() => onChange(kind === each ? null : each)}>
        <KindMark kind={each} />
        {KINDS[each].name}
      </Pill>
    ))}
  </div>
);

export const KindMark = ({ kind }: { kind: Kind }) => (
  <span aria-hidden className={`grid size-7 shrink-0 place-items-center rounded-lg ${KINDS[kind].tint}`}>
    <Icon name={KINDS[kind].icon} className="size-4.5" />
  </span>
);

const spoken = (item: Item) => `${whenOf(item)}, ${item.title}, ${KINDS[item.kind].name}${item.tentative ? ", 예정" : ""}`;

// 넓은 화면의 한 달

function Month({ month, items, today, onOpen }: { month: string; items: Item[]; today: string; onOpen: (item: Item) => void }) {
  const undated = undatedIn(items, month);
  return (
    <>
      {undated.length > 0 && (
        <div className="mb-4 flex flex-wrap items-center gap-2 rounded-2xl bg-paper py-2.5 pr-3 pl-4">
          <p className="mr-1 font-semibold">날짜 미정</p>
          {undated.map((item) => (
            <Band key={keyOf(item)} item={item} className="rounded-lg" onOpen={onOpen} />
          ))}
        </div>
      )}
      <div className="overflow-hidden rounded-2xl border border-line">
        <div aria-hidden className={`grid ${COLUMNS} text-center`}>
          {WEEKDAYS.map((name, index) => (
            <span key={name} className={`py-2 ${index === 0 ? "bg-leaf font-bold text-button" : "text-soft"}`}>
              {index === 0 ? "주일" : name}
            </span>
          ))}
        </div>
        {weeksOf(month).map((week) => (
          <Week key={week[0]} week={week} month={month} items={items} today={today} onOpen={onOpen} />
        ))}
      </div>
    </>
  );
}

function Week({ week, month, items, today, onOpen }: { week: string[]; month: string; items: Item[]; today: string; onOpen: (item: Item) => void }) {
  return (
    <section aria-label={`${koreanDate(week[0]!)}부터 한 주`} className="relative border-t border-line">
      <div aria-hidden className={`absolute inset-0 grid ${COLUMNS}`}>
        {week.map((day, index) => (
          <span key={day} className={`border-line not-first:border-l ${index === 0 ? "bg-leaf" : monthOf(day) === month ? "" : "bg-paper"}`} />
        ))}
      </div>
      <div className={`relative grid min-h-24 auto-rows-min ${COLUMNS} gap-y-1 pb-2`}>
        {week.map((day, index) => (
          <span key={day} style={{ gridColumn: index + 1, gridRow: 1 }} className="flex items-center gap-1 px-1.5 pt-1.5">
            <span
              className={`grid h-8 min-w-8 place-items-center rounded-full px-1.5 tabular-nums ${
                day === today ? "bg-main font-bold" : monthOf(day) !== month ? "text-soft" : index === 0 ? "font-bold text-button" : "font-medium"
              }`}
            >
              {monthOf(day) === month ? Number(day.slice(8)) : `${Number(day.slice(5, 7))}/${Number(day.slice(8))}`}
            </span>
            {day === today && <span className="sr-only">오늘</span>}
          </span>
        ))}
        {bandsOf(items, week).map(({ item, from, to, lane, begins, ends }) => (
          <Band
            key={keyOf(item)}
            item={item}
            style={{ gridColumn: `${from + 1} / ${to + 2}`, gridRow: lane + 2 }}
            className={`${begins ? "ml-1 rounded-l-lg" : ""} ${ends ? "mr-1 rounded-r-lg" : ""}`}
            onOpen={onOpen}
          />
        ))}
      </div>
    </section>
  );
}

const Band = ({ item, className, style, onOpen }: { item: Item; className: string; style?: React.CSSProperties; onOpen: (item: Item) => void }) => (
  <button
    type="button"
    aria-label={spoken(item)}
    style={style}
    className={`press flex min-h-11 min-w-0 items-center gap-1.5 px-2 py-1 text-left text-base leading-tight font-medium hover:brightness-95 tight:px-1.5 ${className} ${
      item.tentative ? "border-2 border-dashed border-edge bg-white" : KINDS[item.kind].tint
    }`}
    onClick={() => onOpen(item)}
  >
    <Icon name={KINDS[item.kind].icon} className="size-4.5 shrink-0" />
    <span className="min-w-0">
      {item.title}
      {item.tentative && <span className="font-normal text-soft"> 예정</span>}
    </span>
  </button>
);

// 휴대폰의 작은 달력과 목록

function SmallMonth({ month, items, today, picked, onPick }: { month: string; items: Item[]; today: string; picked: string | null; onPick: (day: string) => void }) {
  return (
    <div className="mt-3 grid grid-cols-7 text-center">
      {WEEKDAYS.map((name, index) => (
        <span key={name} aria-hidden className={`py-1 ${index === 0 ? "font-bold text-button" : "text-soft"}`}>
          {name}
        </span>
      ))}
      {weeksOf(month)
        .flat()
        .map((day, index) => {
          if (monthOf(day) !== month) return <span key={day} />;
          const here = items.filter((item) => isIn(item, day, day));
          const kinds = KIND_LIST.filter((kind) => here.some((item) => item.kind === kind));
          return (
            <button
              key={day}
              type="button"
              aria-label={`${koreanDate(day)}, 일정 ${here.length}건${day === today ? ", 오늘" : ""}`}
              aria-pressed={day === picked}
              className={`press flex min-h-12.5 flex-col items-center rounded-xl pt-1 tabular-nums aria-pressed:bg-leaf-deep aria-pressed:inset-ring-2 aria-pressed:inset-ring-button ${index % 7 === 0 ? "bg-leaf font-bold text-button" : ""}`}
              onClick={() => onPick(day)}
            >
              <span className={`grid h-7 min-w-7 place-items-center rounded-full ${day === today ? "bg-main font-bold text-ink" : ""}`}>{Number(day.slice(8))}</span>
              <span className="mt-0.5 flex gap-0.75">
                {kinds.map((kind) => (
                  <span key={kind} className={`size-1.75 rounded-full ${KINDS[kind].dot}`} />
                ))}
              </span>
            </button>
          );
        })}
    </div>
  );
}

function Agenda({ month, day, items, onOpen, onAll }: { month: string; day: string | null; items: Item[]; onOpen: (item: Item) => void; onAll: () => void }) {
  const listed = day ? items.filter((item) => isIn(item, day, day)) : [...inMonth(items, month), ...undatedIn(items, month)];
  return (
    <Section
      title={day ? shortDate(day) : `${Number(month.slice(5))}월 일정`}
      action={
        day && (
          <Button tone="text" className="-mr-3" onClick={onAll}>
            한 달 전체
          </Button>
        )
      }
    >
      {listed.length === 0 && <p className="border-y border-line py-5 text-soft">일정이 없습니다.</p>}
      <PlanList items={listed} onOpen={onOpen} />
    </Section>
  );
}

const PlanList = ({ items, onOpen }: { items: Item[]; onOpen: (item: Item) => void }) => (
  <ul className="divide-y divide-line border-y border-line empty:hidden">
    {items.map((item) => (
      <li key={keyOf(item)}>
        <PlanRow item={item} onOpen={onOpen} />
      </li>
    ))}
  </ul>
);

const PlanRow = ({ item, onOpen }: { item: Item; onOpen: (item: Item) => void }) => (
  <button type="button" className="press flex min-h-14 w-full items-center gap-3 rounded-xl px-1 py-2.5 text-left leading-snug hover:bg-paper" onClick={() => onOpen(item)}>
    <KindMark kind={item.kind} />
    <span className="min-w-0 flex-1">
      <span className="block font-semibold">{item.title}</span>
      <span className="block text-soft">
        {whenOf(item)}, {KINDS[item.kind].name}
      </span>
    </span>
    {item.tentative && <Chip tone="plain">예정</Chip>}
  </button>
);

// 한 해

const Year = ({ year, items, today, onOpen }: { year: number; items: Item[]; today: string; onOpen: (item: Item) => void }) => (
  <div className="grid grid-cols-3 items-start gap-4 tight:grid-cols-2 phone:mt-5 phone:grid-cols-1">
    {monthsOf(year).map((month) => {
      const listed = [...items.filter((item) => item.dated && monthOf(item.starts_on) === month), ...undatedIn(items, month)];
      return (
        <section key={month} aria-label={monthName(month)} className="card p-3">
          <a href={`${CALENDAR}/${month}`} className="press flex min-h-11 items-center gap-1 rounded-xl px-2 text-lg font-bold hover:bg-leaf">
            {Number(month.slice(5))}월
            {month === monthOf(today) && <span className="ml-1 rounded-full bg-main px-2.5 text-base font-semibold">이번 달</span>}
            <Icon name="chevron-right" className="ml-auto size-5 text-edge" />
          </a>
          {listed.length === 0 && <p className="px-2 py-2 text-soft">일정 없음</p>}
          <ul>
            {listed.map((item) => (
              <li key={keyOf(item)}>
                <button
                  type="button"
                  aria-label={spoken(item)}
                  className="press flex min-h-11 w-full items-center gap-2 rounded-xl px-2 py-1 text-left leading-snug hover:bg-paper"
                  onClick={() => onOpen(item)}
                >
                  <KindMark kind={item.kind} />
                  <span className="w-19 shrink-0 text-soft tabular-nums">{briefly(item)}</span>
                  <span className="min-w-0 flex-1 font-medium">
                    {item.title}
                    {item.tentative && <span className="font-normal text-soft"> 예정</span>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      );
    })}
  </div>
);

/** 달 이름 아래에 적는 짧은 날짜. "8(일)", "8~10일", "31~1/1" */
function briefly({ dated, starts_on, ends_on }: Item) {
  if (!dated) return "미정";
  const [from, to] = [Number(starts_on.slice(8)), Number(ends_on.slice(8))];
  if (starts_on === ends_on) return `${from}일 ${shortDate(starts_on).slice(-3)}`;
  return monthOf(starts_on) === monthOf(ends_on) ? `${from}~${to}일` : `${from}~${Number(ends_on.slice(5, 7))}/${to}`;
}

/** 빈 달을 열었을 때 다음 일정으로 데려간다. 연말에는 다음 해의 일정표가 이미 있을 수 있다. */
function NextItem({ items, month }: { items: Item[]; month: string }) {
  const [next] = useLoad<YearPlan>(`/calendar?year=${Number(month.slice(0, 4)) + 1}`);
  const after = (list: Item[]) => list.find((item) => item.dated && monthOf(item.starts_on) > month);
  const found = after(items) ?? (next.state === "ready" ? after(next.data.items) : undefined);
  return (
    <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-paper p-4 leading-snug phone:mt-4">
      <Icon name="calendar-days" className="size-6 text-button" />
      <p className="min-w-48 flex-1">
        <b className="font-semibold">{monthName(month)}에는 일정이 없습니다</b>
        {found && (
          <span className="block text-soft">
            다음 일정은 {koreanDate(found.starts_on)} {found.title}입니다.
          </span>
        )}
      </p>
      {found && <LinkButton href={`${CALENDAR}/${monthOf(found.starts_on)}`}>{monthName(monthOf(found.starts_on))} 보기</LinkButton>}
    </div>
  );
}
