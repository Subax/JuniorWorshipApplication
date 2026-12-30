import { type ReactNode, useState } from "react";
import { IconButton } from "../../Stage";
import { Icon } from "../../icons";
import { Bar, Button, LinkButton, Loaded, Section, monthDay, shortDate, todayInKorea, useLoad } from "../../ui";
import { shiftDay, sundayBefore } from "../DayPicker";

interface Week {
  held_on: string;
  /** 출석 기록이 하나라도 있는 주일. */
  held: boolean;
  /** 명단을 처음 등록하기 전의 주일이면 false. */
  listed: boolean;
  enrolled: number;
  present: number;
  late: number;
  absent: number;
  unknown: number;
}
interface Summary {
  from: string;
  sunday: string;
  attendance: Week;
  /** 오래된 주일부터 네 번. */
  recent: Week[];
  newcomers: { joined: number; in_course: number };
  care: { weeks: number; absent: number; waiting: number; unclear: number; birthdays: number; contacts: number };
}

/** 교역자 보고에 쓰는 한 장. 이름과 순위 없이 숫자만 있다. */
export function WeeklyScreen() {
  const last = sundayBefore(todayInKorea());
  const [sunday, setSunday] = useState(last);
  const [load, reload] = useLoad<Summary>(`/weekly?sunday=${sunday}`);
  return (
    <div className="mx-auto flex w-full max-w-180 flex-1 flex-col">
      <div className="mb-4 -ml-3 flex items-center gap-1">
        <IconButton icon="chevron-left" label="이전 주일" onClick={() => setSunday(shiftDay(sunday, -7))} />
        <h2 aria-live="polite" className="text-[1.625rem] leading-tight font-bold tracking-tight">
          {shortDate(sunday)}
        </h2>
        <IconButton icon="chevron-right" label="다음 주일" disabled={sunday >= last} onClick={() => setSunday(shiftDay(sunday, 7))} />
      </div>
      <Loaded load={load} retry={reload}>
        {(summary) => <Sheet summary={summary} />}
      </Loaded>
    </div>
  );
}

/** 새 창에 종이 화면을 열고 인쇄 창까지 띄운다. 인쇄 창이 뜨지 않는 기기에서도 종이 화면은 남는다. */
function print(sunday: string) {
  const paper = open(`/api/weekly/print?sunday=${sunday}`, "_blank");
  paper?.addEventListener("load", () => paper.print());
}

function Sheet({ summary: { from, sunday, attendance: now, recent, newcomers, care } }: { summary: Summary }) {
  return (
    <>
      <p className="text-soft">
        {monthDay(from)}부터 {monthDay(sunday)}까지의 기록입니다.
      </p>
      <Section title="출석" icon="clipboard-check">
        {now.held ? (
          <>
            <div className="flex flex-wrap items-end gap-x-10 gap-y-4 rounded-3xl bg-paper p-6 phone:p-5">
              <p className="leading-none">
                <span className="text-[3.5rem] font-bold tracking-tight">{now.present}</span>
                <span className="ml-1 text-xl font-semibold">명 출석</span>
                <span className="mt-2 block text-soft">{now.listed ? `명단 ${now.enrolled}명` : "명단 없음"}</span>
              </p>
              <dl className="flex gap-8">
                <Small name="지각" fill="bg-late">{now.late}</Small>
                {now.listed && <Small name="결석" fill="bg-absent">{now.absent}</Small>}
                {now.listed && <Small name="미입력">{now.unknown}</Small>}
              </dl>
            </div>
            {now.listed && now.unknown > 0 && (
              <p className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-sun py-2.5 pr-2.5 pl-4 leading-snug text-sun-ink">
                <Icon name="triangle-alert" className="size-5" />
                <span className="min-w-52 flex-1">출석을 입력하지 않은 아이가 {now.unknown}명 있어 숫자가 달라질 수 있습니다.</span>
                <LinkButton href={`#/attendance/${sunday}`}>출석 입력</LinkButton>
              </p>
            )}
          </>
        ) : (
          <p className="border-y border-line py-5 text-soft">{now.listed ? "이 주일에는 출석 기록이 없습니다." : "명단을 처음 등록하기 전의 주일이라 명단 없음으로 표시합니다."}</p>
        )}
      </Section>
      <Section title={`최근 ${recent.length}주 출석`} icon="chart-column">
        <Bars weeks={recent} />
      </Section>
      <div className="mt-7 grid grid-cols-2 gap-x-8 gap-y-7 phone:grid-cols-1">
        <Section title="새 친구" icon="sprout">
          <Rows
            rows={[
              ["이번 주 등록", `${newcomers.joined}명`],
              ["환영 과정 진행", `${newcomers.in_course}명`],
            ]}
          />
        </Section>
        <div>
          <Section title="돌봄" icon="heart-handshake">
            <Rows
              rows={[
                [`${care.weeks}주 이상 연속 결석`, `${care.absent}명`],
                ["그중 연락 전", `${care.waiting}명`],
                ["출석을 입력하지 않아 알 수 없음", `${care.unclear}명`],
                ["이번 주 생일", `${care.birthdays}명`],
                ["이번 주 연락", `${care.contacts}건`],
              ]}
            />
          </Section>
        </div>
      </div>
      <Bar title="이름과 순위는 담지 않습니다" note="A4 한 장으로 인쇄합니다.">
        <Button icon="printer" onClick={() => print(sunday)}>
          인쇄
        </Button>
      </Bar>
    </>
  );
}

/** fill은 출석부와 같은 색. 색이 없는 숫자도 있다. */
const Small = ({ name, fill, children }: { name: string; fill?: string; children: ReactNode }) => (
  <div className="flex flex-col-reverse leading-snug">
    <dt className="flex items-center gap-1.5 text-soft">
      {fill && <span aria-hidden className={`size-3 rounded-full ${fill}`} />}
      {name}
    </dt>
    <dd className="text-[1.75rem] font-semibold tracking-tight">{children}</dd>
  </div>
);

const Rows = ({ rows }: { rows: [string, string][] }) => (
  <dl className="divide-y divide-line border-y border-line">
    {rows.map(([name, value]) => (
      <div key={name} className="flex min-h-12 items-center justify-between gap-4">
        <dt className="text-soft">{name}</dt>
        <dd className="text-lg font-semibold tabular-nums">{value}</dd>
      </div>
    ))}
  </dl>
);

/** 막대마다 숫자를 적어 두어 높이를 눈으로 재지 않아도 된다. */
function Bars({ weeks }: { weeks: Week[] }) {
  const most = Math.max(1, ...weeks.map((week) => week.present));
  return (
    <ol className="mb-10 flex items-end gap-4 border-b border-rim phone:gap-2">
      {weeks.map((week) => (
        <li key={week.held_on} className="flex flex-1 flex-col items-center">
          <span className={week.held ? "text-lg font-semibold tabular-nums" : "text-center text-base leading-snug text-soft"}>{week.held ? `${week.present}명` : week.listed ? "기록 없음" : "명단 없음"}</span>
          <span aria-hidden className="mt-1 w-full max-w-16 rounded-t bg-main" style={{ height: week.held ? `${(week.present / most) * 7}rem` : 0 }} />
          <span className="order-last -mb-8 pt-1.5 text-base text-soft">{monthDay(week.held_on)}</span>
        </li>
      ))}
    </ol>
  );
}
