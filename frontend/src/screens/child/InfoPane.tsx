import type { ReactNode } from "react";
import { IconButton } from "../../Stage";
import { Icon, type IconName } from "../../icons";
import { Private, useHidden } from "../../privacy";
import { monthDay } from "../../ui";
import type { ChildPage } from "./form";

const STATES = {
  on_time: { name: "정시", look: "bg-main" },
  late: { name: "지각", look: "bg-leaf-deep inset-ring-2 inset-ring-main" },
  absent: { name: "결석", look: "bg-line" },
};
const BLANK = { name: "출석 기록 없음", look: "inset-ring-[1.5px] inset-ring-edge" };
const NEXT_SHOWN = 5;

export function InfoPane({ page, closable, onClose }: { page: ChildPage; closable: boolean; onClose: () => void }) {
  const { sundays, balance } = page.auto;
  const arrived = sundays.filter(({ state }) => state === "on_time" || state === "late").length;
  const next = page.document.records.filter((record) => record.next).slice(0, NEXT_SHOWN);
  return (
    <aside
      aria-label="정보"
      className="w-84 shrink-0 overflow-y-auto border-l border-line bg-white px-5.5 pt-5 pb-8 rail:w-76 tight:absolute tight:inset-y-0 tight:right-0 tight:z-10 tight:shadow-float phone:fixed phone:inset-x-0 phone:top-auto phone:bottom-0 phone:z-40 phone:max-h-[82dvh] phone:w-auto phone:rounded-t-[1.75rem] phone:shadow-[0_0_0_100vmax_color-mix(in_srgb,var(--color-ink)_26%,transparent)]"
    >
      {closable && (
        <div className="-mt-2 mb-2 flex items-center justify-between">
          <b className="font-semibold">정보</b>
          <IconButton icon="x" label="닫기" onClick={onClose} />
        </div>
      )}
      <Allergy allergies={page.document.safety.allergies as string[] | null} />
      <Part icon="calendar-days" title="출석" note={`${sundays.length}주 중 ${arrived}번`}>
        <ol className="my-1.5 flex gap-1.5">
          {sundays.map(({ held_on, state }) => {
            const { name, look } = state ? STATES[state] : BLANK;
            return <li key={held_on} aria-label={`${monthDay(held_on)} ${name}`} title={`${monthDay(held_on)} ${name}`} className={`h-8.5 flex-1 rounded-lg ${look}`} />;
          })}
        </ol>
        <p className="flex justify-between text-base text-soft">
          <span>{monthDay(sundays[0]!.held_on)}</span>
          <span>{monthDay(sundays.at(-1)!.held_on)}</span>
        </p>
        {sundays.some((sunday) => sunday.state === "late") && <p className="text-base text-soft">테두리가 있는 연한 칸은 지각입니다.</p>}
      </Part>
      <Part icon="gem" title="달란트" note={<b className="font-semibold text-ink">{balance}개</b>} />
      <Part icon="list-checks" title="다음 할 일">
        {next.length === 0 && <p className="text-soft">적어 둔 일이 없습니다.</p>}
        <ul className="space-y-1.5">
          {next.map((record) => (
            <li key={record.id} className="leading-snug">
              <Private wide>{record.next}</Private>
              <span className="block text-base text-soft">
                {monthDay(record.date)} {record.type}
              </span>
            </li>
          ))}
        </ul>
      </Part>
    </aside>
  );
}

function Allergy({ allergies }: { allergies: string[] | null }) {
  const hidden = useHidden();
  if (hidden)
    return (
      <p className="rounded-2xl bg-paper p-4">
        <Private>{null}</Private>
      </p>
    );
  if (allergies?.length === 0)
    return (
      <p className="flex gap-3 rounded-2xl bg-paper p-4 leading-snug">
        <Icon name="check" className="size-5.5 text-button" />
        알레르기가 없습니다
      </p>
    );
  return (
    <p className="flex gap-3 rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
      <Icon name="triangle-alert" className="size-5.5" />
      <span>
        <b className="font-semibold">{allergies ? `${allergies.join(", ")} 알레르기` : "알레르기 미입력"}</b>
        {!allergies && <span className="block">보호자에게 확인해 주세요</span>}
      </span>
    </p>
  );
}

const Part = ({ icon, title, note, children }: { icon: IconName; title: string; note?: ReactNode; children?: ReactNode }) => (
  <section className="mt-4.5 border-t border-line pt-4 first-of-type:border-0">
    <h3 className="mb-1 flex items-center gap-2 font-semibold">
      <Icon name={icon} className="size-5.5 text-button" />
      {title}
      <span className="ml-auto font-normal text-soft">{note}</span>
    </h3>
    {children}
  </section>
);
