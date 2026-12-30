import type { ReactNode } from "react";
import { Icon, type IconName } from "./icons";
import { HideToggle } from "./privacy";
import { useWidth } from "./screen";

/** 가운데 종이. 위쪽 줄의 오른쪽에는 어느 화면에서나 이름 가림이 있다. */
export function Stage({
  title,
  back,
  tabs,
  bare,
  extra,
  scrollKey,
  children,
}: {
  title: ReactNode;
  back?: string;
  tabs?: ReactNode;
  /** 홈처럼 종이 없이 빛이 비치는 바탕을 쓸 때 위쪽 줄에 넣을 내용. */
  bare?: ReactNode;
  extra?: ReactNode;
  /** 값이 바뀌면 맨 위부터 다시 보여 준다. 없으면 안쪽에서 직접 스크롤한다. */
  scrollKey?: string;
  children: ReactNode;
}) {
  const { tight } = useWidth();
  return (
    <main
      className={`relative flex min-h-0 min-w-0 flex-1 flex-col ${bare ? "" : "overflow-hidden bg-white shadow-[0_0_0_1px_var(--color-line),var(--shadow-lift)] phone:shadow-none"} my-2 mr-2 rounded-[1.375rem] phone:m-0 phone:rounded-none`}
    >
      <header className={`flex h-16 shrink-0 items-center gap-2 pr-3 pl-6 phone:h-15 phone:pr-2 phone:pl-5 ${bare ? "" : "border-b border-line"}`}>
        {back && (
          <a href={back} className="press -ml-3 flex min-h-11 items-center gap-1 rounded-xl px-2 font-semibold whitespace-nowrap text-button">
            <Icon name="chevron-left" />
            목록
          </a>
        )}
        {bare || <h1 className="shrink truncate text-xl font-bold tracking-tight">{title}</h1>}
        {!tight && tabs && <div className="ml-4">{tabs}</div>}
        <span className="flex-1" />
        <HideToggle className="shrink-0" />
        {extra}
      </header>
      {tight && tabs && <div className="shrink-0 border-b border-line px-5 py-2.5 phone:px-4">{tabs}</div>}
      {scrollKey === undefined ? (
        <div className="relative flex min-h-0 flex-1">{children}</div>
      ) : (
        <div key={scrollKey} className="flex min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain px-7 py-6 phone:px-5 phone:py-5">
          {children}
        </div>
      )}
    </main>
  );
}

export const IconButton = ({ icon, label, pressed, onClick }: { icon: IconName; label: string; pressed?: boolean; onClick: () => void }) => (
  <button
    type="button"
    aria-label={label}
    title={label}
    aria-pressed={pressed}
    onClick={onClick}
    className="press grid size-11 shrink-0 place-items-center rounded-xl text-soft hover:bg-leaf aria-pressed:bg-leaf aria-pressed:text-button"
  >
    <Icon name={icon} />
  </button>
);

/** 이름을 훑을 때 구분을 돕는 옅은 바탕색. 노랑은 확인할 일에만 쓰므로 뺐다. */
const TINTS = ["bg-leaf-deep", "bg-[#edf5bf]", "bg-[#d5ecf0]", "bg-[#fbe4d0]", "bg-[#e8e1f5]"];

export const Avatar = ({ letter, id = 0 }: { letter: string; id?: number }) => (
  <span aria-hidden className={`grid size-10 shrink-0 place-items-center rounded-full text-base font-semibold ${TINTS[id % TINTS.length]}`}>
    {letter}
  </span>
);
