import type { ReactNode } from "react";
import { Icon } from "./icons";

/** 아이들이 쓰는 모든 화면의 바탕. 왼쪽 위의 둥근 화살표는 한 번에 한 단계만 돌아간다. */
export function Meadow({ title, onBack, tools, children }: { title: string; onBack?: () => void; tools?: ReactNode; children: ReactNode }) {
  return (
    <main className="light-kids relative isolate flex min-h-dvh flex-col text-xl sm:text-2xl">
      <svg viewBox="0 0 1200 260" preserveAspectRatio="none" aria-hidden className="absolute inset-x-0 bottom-0 -z-10 h-[30vh] w-full fill-button">
        <path className="opacity-[0.14]" d="M0 130C200 40 420 60 640 130s420 70 560 0v130H0z" />
        <path className="opacity-[0.18]" d="M0 200c260-90 460-40 700 0s380 20 500-30v90H0z" />
      </svg>
      <header className="flex min-h-21 flex-wrap items-center gap-3 px-5 py-4 sm:min-h-30 sm:gap-5 sm:px-9 sm:py-7">
        {onBack && (
          <button
            type="button"
            aria-label="돌아가기"
            className="press grid size-13 shrink-0 place-items-center rounded-full bg-white shadow-[0_0_0_1px_color-mix(in_srgb,var(--color-ink)_14%,transparent),0_10px_24px_-12px_color-mix(in_srgb,var(--color-ink)_55%,transparent)] sm:size-16"
            onClick={onBack}
          >
            <Icon name="arrow-left" className="size-7 stroke-[2.25] sm:size-7.5" />
          </button>
        )}
        <p className="grow font-bold">{title}</p>
        {tools}
      </header>
      {children}
    </main>
  );
}

export const KidsTitle = ({ children }: { children: ReactNode }) => (
  <h1 className="text-center text-[2rem] leading-tight font-bold tracking-tight sm:text-[3.25rem]">{children}</h1>
);
