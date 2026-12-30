import type { ReactNode } from "react";
import type { Church } from "./api";
import { backdropStyle } from "./church";
import { Emblem, Icon } from "./icons";

/** 아이들이 쓰는 모든 화면의 바탕. 왼쪽 위의 둥근 화살표는 한 번에 한 단계만 돌아간다. */
export function Meadow({
  title,
  church,
  onBack,
  tools,
  children,
}: {
  title: string;
  /** 있으면 교회가 고른 배경 사진과 로고를 쓴다. */
  church?: Church;
  onBack?: () => void;
  tools?: ReactNode;
  children: ReactNode;
}) {
  const picture = church?.backgrounds.tablet;
  return (
    <main className={`relative isolate flex min-h-dvh flex-col text-xl sm:text-2xl ${picture ? "" : "light-kids"}`}>
      {/* 이름 목록이 길어도 사진은 화면 크기에 맞춰 제자리에 있다. */}
      {picture ? <div className="fixed inset-0 -z-10" style={backdropStyle(picture)} /> : <Hills />}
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
        <p className="flex grow items-center gap-3 font-bold">
          {church?.logo && <Emblem logo={church.logo} className="size-9 sm:size-12" />}
          {title}
        </p>
        {tools}
      </header>
      {children}
    </main>
  );
}

/** 사진을 고르지 않은 교회의 바탕에 그리는 언덕. */
export const Hills = ({ className = "h-[30vh]" }: { className?: string }) => (
  <svg viewBox="0 0 1200 260" preserveAspectRatio="none" aria-hidden className={`absolute inset-x-0 bottom-0 -z-10 w-full fill-button ${className}`}>
    <path className="opacity-[0.14]" d="M0 130C200 40 420 60 640 130s420 70 560 0v130H0z" />
    <path className="opacity-[0.18]" d="M0 200c260-90 460-40 700 0s380 20 500-30v90H0z" />
  </svg>
);

export const KidsTitle = ({ children }: { children: ReactNode }) => (
  <h1 className="text-center text-[2rem] leading-tight font-bold tracking-tight sm:text-[3.25rem]">{children}</h1>
);
