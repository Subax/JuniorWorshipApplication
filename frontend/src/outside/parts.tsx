import type { ReactNode } from "react";
import type { Church } from "../api";
import { useCopy } from "../copy";
import { Icon } from "../icons";
import { Button } from "../ui";

/** 휴대폰 한 화면. 제목은 위에, 다음으로 가는 버튼은 엄지가 닿는 아래에 둔다. */
export function Sheet({
  church,
  name,
  back,
  step,
  title,
  note,
  problem,
  action,
  children,
}: {
  church: Pick<Church, "name" | "ministry">;
  /** 신청받는 일의 이름. */
  name: string;
  /** 앞 화면의 주소. 주소를 바꾸지 않는 미리보기에서는 누를 때 할 일. */
  back?: string | (() => void);
  /** 전체 중 몇 번째 화면인지. */
  step?: [now: number, all: number];
  title: ReactNode;
  note?: ReactNode;
  /** 빠진 것이나 보내지 못한 이유. 긴 화면에서도 보이도록 버튼 바로 위에 붙인다. */
  problem?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
}) {
  const Back = typeof back === "string" ? "a" : "button";
  return (
    <div className="min-h-dvh bg-[linear-gradient(var(--color-leaf-deep),var(--color-paper)_24rem)]">
      <main className="mx-auto flex min-h-dvh max-w-120 flex-col px-5 pt-3 text-lg">
        <header className="flex min-h-13 items-center gap-1">
          {back && (
            <Back
              {...(typeof back === "string" ? { href: back } : { type: "button" as const, onClick: back })}
              className="press -ml-3 flex min-h-12 items-center gap-1 rounded-xl px-2 font-semibold whitespace-nowrap"
            >
              <Icon name="chevron-left" />
              이전
            </Back>
          )}
          <p className="min-w-0 leading-snug">
            <b className="font-semibold">{name}</b>
            <span className="block text-base text-soft">
              {church.name} {church.ministry}
            </span>
          </p>
        </header>
        {step && (
          <div role="img" aria-label={`전체 ${step[1]}단계 중 ${step[0]}단계`} className="mt-3 flex gap-1.5">
            {Array.from({ length: step[1] }, (_, at) => (
              <i key={at} className={`h-1.5 flex-1 rounded-full ${at < step[0] ? "bg-button" : "bg-line"}`} />
            ))}
          </div>
        )}
        <h1 className="mt-7 text-[1.75rem] leading-tight font-bold tracking-tight">{title}</h1>
        {note && <div className="mt-1.5 text-soft">{note}</div>}
        <div className="mt-6 pb-6">{children}</div>
        {action && (
          <div className="sticky bottom-0 mt-auto bg-linear-to-t from-paper from-75% to-transparent pt-6 pb-[max(1.25rem,env(safe-area-inset-bottom))]">
            {problem && (
              <p role="alert" className="mb-3 rounded-2xl bg-white px-4 py-3 leading-snug font-semibold whitespace-pre-line text-danger shadow-[0_0_0_1px_var(--color-line),var(--shadow-lift)]">
                {problem}
              </p>
            )}
            {action}
          </div>
        )}
      </main>
    </div>
  );
}

/** 화면 아래의 큰 버튼. */
export const Next = ({ children, ...rest }: Parameters<typeof Button>[0]) => (
  <Button type="submit" className="min-h-14 w-full rounded-2xl text-xl" {...rest}>
    {children}
  </Button>
);

/** 다른 앱에 그대로 옮겨 적을 값 한 줄. */
export function CopyRow({ label, value, copied = value, what, strong = false }: {
  label: ReactNode;
  value: string;
  /** 화면에 보이는 글자와 복사할 글자가 다를 때. 금액은 숫자만 복사한다. */
  copied?: string;
  /** 알림에 쓰는 이름과 조사. */
  what: string;
  /** 틀리면 안 되는 값. */
  strong?: boolean;
}) {
  const copy = useCopy();
  return (
    <div className={`flex items-center gap-3 py-3.5 pr-3.5 pl-5 ${strong ? "bg-sun" : ""}`}>
      <p className="min-w-0 flex-1 leading-snug">
        <span className={`block text-base ${strong ? "text-sun-ink" : "text-soft"}`}>{label}</span>
        <b className={`break-all tabular-nums ${strong ? "text-2xl" : "text-xl"} font-bold`}>{value}</b>
      </p>
      <Button tone="plain" icon="copy" aria-label={`${what.replace(/[을를]$/, "")} 복사`} onClick={() => copy(copied, what)}>
        복사
      </Button>
    </div>
  );
}


/** 이름과 값을 한 줄씩. 값이 없는 줄은 나오지 않는다. */
export const Facts = ({ rows }: { rows: [name: string, value: ReactNode][] }) => (
  <dl className="divide-y divide-line rounded-3xl bg-white px-5 py-1 leading-snug shadow-[0_0_0_1px_var(--color-line)]">
    {rows.map(
      ([name, value]) =>
        value && (
          <div key={name} className="flex gap-4 py-3">
            <dt className="w-20 shrink-0 text-soft">{name}</dt>
            <dd className="min-w-0 flex-1 font-semibold whitespace-pre-line">{value}</dd>
          </div>
        ),
    )}
  </dl>
);
