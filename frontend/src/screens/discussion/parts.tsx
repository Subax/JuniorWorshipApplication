import type { ReactNode } from "react";
import { Icon, type IconName } from "../../icons";
import { useWidth } from "../../screen";
import { STAGE_NAMES, type Talk, clockOf, leftText, untilText, useLeft } from "./talk";

/** 가운데 내용과 오른쪽 도움 칸. 좁은 화면에서는 도움 칸이 내용 아래로 온다. dock은 화면 아래에 붙는 줄이다. */
export function Layout({ aside, dock, children }: { aside?: ReactNode; dock?: ReactNode; children: ReactNode }) {
  const { tight } = useWidth();
  // 감싸는 상자가 없어야 dock이 낮은 화면에서도 맨 아래에 붙는다.
  if (tight || !aside)
    return (
      <>
        <div className="max-w-208">{children}</div>
        {aside && <div className="mt-7 max-w-208 space-y-4">{aside}</div>}
        {dock}
      </>
    );
  return (
    <div className="flex flex-1 gap-8">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="max-w-208">{children}</div>
        {dock}
      </div>
      <aside className="w-72 shrink-0 space-y-4 pb-6">{aside}</aside>
    </div>
  );
}

/** 다섯 단계 중 지금 있는 곳. */
export function Steps({ talk }: { talk: Talk }) {
  const { phone } = useWidth();
  return (
    <div className="mb-5">
      <ol aria-label="진행 단계" className="grid max-w-208 grid-cols-5 gap-1.5">
        {STAGE_NAMES.map((name, at) => {
          const past = talk.finished || at + 1 < talk.stage;
          const here = !talk.finished && at + 1 === talk.stage;
          return (
            <li key={name} aria-current={here ? "step" : undefined}>
              <span className={`block h-1.5 rounded-full ${here ? "bg-button" : past ? "bg-main" : "bg-leaf"}`} />
              <span className={phone ? "sr-only" : `mt-2 flex items-center gap-1.5 leading-snug ${here ? "font-bold" : "text-soft"}`}>
                {past ? <Icon name="check" className="size-4.5" /> : <span className="tabular-nums">{at + 1}</span>}
                {name}
              </span>
            </li>
          );
        })}
      </ol>
      {phone && (
        <p className="mt-2 font-bold">
          {talk.finished ? "모든 단계 완료" : `${STAGE_NAMES.length}단계 중 ${talk.stage}단계, ${STAGE_NAMES[talk.stage - 1]}`}
        </p>
      )}
    </div>
  );
}

/** 모임은 초까지, 3일 진행은 마감 시각과 남은 시간을 보여 준다. */
export function Clock({ talk }: { talk: Talk }) {
  const left = useLeft(talk);
  if (left === null || talk.due_at === null) return null;
  const over = left === 0;
  if (talk.mode === "days")
    return (
      <p role="timer" className="flex min-h-11.5 items-center gap-2 rounded-2xl bg-paper px-4 py-1.5 leading-snug">
        <Icon name="clock" className="size-5.5 text-button" />
        <span>
          <b className="font-semibold">{leftText(left)}</b>
          {!over && <span className="ml-2 text-soft">{untilText(talk.due_at)}</span>}
        </span>
      </p>
    );
  return (
    <p role="timer" aria-label={over ? "시간 종료" : `${clockOf(left)} 남음`} className="flex min-h-11.5 items-center gap-2.5 rounded-2xl bg-paper px-4">
      <Icon name="clock" className="size-5.5 text-button" />
      <b className={over ? "font-semibold" : "text-2xl leading-none font-bold tabular-nums"}>{over ? "시간 종료" : clockOf(left)}</b>
    </p>
  );
}

/** 도움 칸의 상자 하나. */
export const Panel = ({ icon, title, children }: { icon: IconName; title: string; children: ReactNode }) => (
  <section className="card p-5">
    <h2 className="mb-2 flex items-center gap-2 text-lg font-bold">
      <Icon name={icon} className="size-5.5 text-button" />
      {title}
    </h2>
    {children}
  </section>
);

/** 카드에 달린 다른 생각들. 이름은 실행 계획 단계부터 나온다. */
export const Replies = ({ list }: { list: { text: string; mine: boolean; by: string | null }[] }) =>
  list.length > 0 && (
    <ul className="mt-2 space-y-1 border-l-3 border-leaf-deep pl-3">
      {list.map((reply, index) => (
        <li key={index} className="leading-snug text-soft">
          {reply.text}
          {(reply.by || reply.mine) && <span className="ml-1.5 whitespace-nowrap text-button">{reply.by ?? "내 의견"}</span>}
        </li>
      ))}
    </ul>
  );
