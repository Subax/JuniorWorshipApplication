import { useEffect } from "react";
import { Icon } from "../../icons";
import { useWidth } from "../../screen";
import { LinkButton, Loaded, Notice, Section, useLoad } from "../../ui";
import { Away, type Happening, Points, Roll, useCounts } from "./Check";

/** 만지지 않으면 이 시간 뒤에 아이들 화면으로 돌아간다. */
const IDLE_MS = 5 * 60_000;

/** 태블릿에서 선생님이 쓰는 인원 확인. 아이들 화면과 바탕색과 모양이 달라 섞이지 않는다. path는 주소에서 check 뒤에 붙은 값. */
export function CheckTablet({ path: [eventId, kind, point] }: { path: string[] }) {
  const { load, reload, away } = useCounts<Happening[]>("/tablet/events");
  const { phone, tight } = useWidth();
  useEffect(() => {
    const home = () => (location.hash = "#/");
    let timer = setTimeout(home, IDLE_MS);
    const restart = () => {
      clearTimeout(timer);
      timer = setTimeout(home, IDLE_MS);
    };
    addEventListener("pointerdown", restart);
    return () => {
      clearTimeout(timer);
      removeEventListener("pointerdown", restart);
    };
  }, []);

  const events = load.state === "ready" ? load.data : [];
  const event = events.find(({ id }) => `${id}` === eventId);
  const picked = event?.points.find((each) => each.kind === kind && `${each.id}` === point);
  return (
    <main data-phone={phone || undefined} data-tight={tight || undefined} className="flex h-dvh flex-col bg-white">
      <header className="flex min-h-16 shrink-0 flex-wrap items-center gap-x-3 border-b-4 border-button bg-white px-4 py-2">
        <a href={picked ? "#/check" : "#/"} className="press flex min-h-12 items-center gap-1 rounded-xl px-2 font-semibold text-button">
          <Icon name="chevron-left" />
          {picked ? "목록" : "아이들 화면"}
        </a>
        <h1 className="flex-1 text-xl leading-tight font-bold tracking-tight">{event?.name ?? "인원 확인"}</h1>
        <span className="inline-flex min-h-8 items-center gap-1.5 rounded-full bg-ink px-3 text-base font-semibold text-white">
          <Icon name="user-round" className="size-4.5" />
          선생님 화면
        </span>
      </header>
      <div key={`${eventId}/${kind}/${point}`} className="relative flex min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain px-7 py-6 phone:px-5 phone:pt-5">
        <Loaded load={load} retry={reload}>
          {() =>
            events.length === 0 ? (
              <Notice icon="tent" title="오늘은 진행 중인 행사가 없습니다.">
                <LinkButton href="#/">아이들 화면</LinkButton>
              </Notice>
            ) : event && picked ? (
              <Roll eventId={event.id} point={picked} away={away} />
            ) : (
              <>
                {away && <Away />}
                {events.map(({ id, name, points }) => (
                  <Section key={id} title={name} icon="tent">
                    <Points points={points} base={`#/check/${id}`} />
                  </Section>
                ))}
              </>
            )
          }
        </Loaded>
      </div>
    </main>
  );
}

/** 행사 날에만 아이들 화면의 위쪽에 나오는 작은 길. */
export function CheckLink() {
  const [load] = useLoad<Happening[]>("/tablet/events");
  if (load.state !== "ready" || load.data.length === 0) return null;
  return (
    <a href="#/check" className="press inline-flex min-h-12 items-center gap-2 rounded-full bg-white px-5 text-lg font-semibold shadow-[0_0_0_1px_var(--color-rim)]">
      <Icon name="list-checks" className="size-5.5 text-button" />
      선생님용 인원 확인
    </a>
  );
}
